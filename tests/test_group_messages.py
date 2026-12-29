from types import SimpleNamespace
from unittest.mock import AsyncMock

from nonebot.compat import model_dump
from nonebot.drivers import Response
import pytest

from nonebot.adapters.qq import (
    Adapter,
    Bot,
    GroupAtMessageCreateEvent,
    GroupAtNudgeEvent,
    GroupMessageCreateEvent,
    GroupNudgeEvent,
)
from nonebot.adapters.qq.bot import _check_at_me, _check_reply
from nonebot.adapters.qq.config import BotInfo, Config
from nonebot.adapters.qq.models import Dispatch, GroupQQMessage, Nudge


def group_event(event_type="GROUP_MESSAGE_CREATE", **fields):
    return Adapter.payload_to_event(
        Dispatch(
            type=event_type,
            id="event",
            data={
                "id": "message",
                "group_openid": "group",
                "timestamp": "2026-12-24T21:53:39+08:00",
                "author": {"id": "user", "member_openid": "user", "username": "小华"},
                "content": "",
                **fields,
            },
        )
    )


def nudge_data(is_you):
    return {
        "from": {"id": "user", "member_openid": "user", "username": "小华"},
        "to": {
            "id": "target",
            "member_openid": "target",
            "member_nickname": "群昵称",
            "username": "机器人",
            "union_openid": "union",
            "bot": True,
            "is_you": is_you,
        },
        "action": "戳一戳",
    }


@pytest.mark.parametrize(
    ("event_type", "expected"),
    [
        ("GROUP_MESSAGE_CREATE", GroupNudgeEvent),
        ("GROUP_AT_MESSAGE_CREATE", GroupAtNudgeEvent),
    ],
)
@pytest.mark.parametrize("is_you", [True, False])
def test_group_nudge(event_type, expected, is_you):
    content = "<@other>戳了戳你"
    event = group_event(
        event_type, message_type=104, content=content, nudge=nudge_data(is_you)
    )
    assert isinstance(event, expected)
    assert isinstance(event, GroupNudgeEvent)
    assert isinstance(event, GroupMessageCreateEvent)
    assert isinstance(event, GroupAtMessageCreateEvent) == event_type.startswith(
        "GROUP_AT"
    )
    assert event.get_event_name() == event_type
    assert event.get_type() == "message"
    assert event.get_user_id() == "user"
    assert event.get_session_id() == "group_group_user"
    assert event.author.member_role is None
    assert not event.author.bot
    assert event.nudge.action == "戳一戳"
    assert event.nudge.from_.member_nickname == "小华"
    assert event.nudge.to.member_nickname == "群昵称"
    assert event.nudge.to.union_openid == "union"
    assert event.nudge.to.bot
    assert event.is_tome() is is_you
    assert model_dump(event.nudge, by_alias=True)["from"]["member_openid"] == "user"
    assert Nudge(**model_dump(event.nudge)) == event.nudge
    _check_at_me(SimpleNamespace(), event)
    assert event.is_tome() is is_you
    assert event.original_message == event.get_message()
    assert event.get_message().extract_plain_text() == content


def test_group_nudge_requires_structure():
    event = group_event(content="小华戳了戳你", message_type=0)
    assert type(event) is GroupMessageCreateEvent
    assert event.nudge is None
    assert not event.is_tome()
    partial = group_event(message_type=104, content="戳一戳")
    assert partial.nudge is None
    assert partial.get_message().extract_plain_text() == "戳一戳"


@pytest.mark.parametrize(
    "event_type", ["GROUP_MESSAGE_CREATE", "GROUP_AT_MESSAGE_CREATE"]
)
async def test_voice_reply_without_element_index(event_type):
    voice = {
        "content_type": "voice",
        "url": "example.org/voice.silk",
        "voice_wav_url": "example.org/voice.wav",
        "asr_refer_text": "语音转文字",
    }
    event = group_event(
        event_type,
        message_type=103,
        message_scene={"ext": ["ref_msg_idx=ref"]},
        attachments=[voice],
        msg_elements=[{"content": "引用正文", "attachments": [voice]}],
    )
    await _check_reply(SimpleNamespace(), event)
    assert event.reply.content == "引用正文"
    assert event.reply.attachments[0].asr_refer_text == "语音转文字"
    for message in (event.get_message(), event.get_reply_message()):
        assert message["audio"][0].data == {
            "url": "https://example.org/voice.silk",
            "voice_wav_url": "https://example.org/voice.wav",
            "asr_refer_text": "语音转文字",
        }


def test_group_mention_and_nested_elements():
    event = group_event(
        content="<@member> <@all>",
        mentions=[
            {
                "id": "legacy",
                "member_openid": "member",
                "scope": "single",
                "username": "用户",
                "member_nickname": "群昵称",
            },
            {"scope": "all", "is_you": False},
        ],
        message_type=101,
        msg_elements=[
            {
                "message_type": 102,
                "msg_elements": [
                    {
                        "message_type": 3,
                        "ark_data": {"ark_type": "map", "fields": {"address": "地点"}},
                    }
                ],
            }
        ],
    )
    assert isinstance(event, GroupQQMessage)
    assert event.get_message()["mention_user"][0].data["username"] == "用户"
    assert len(event.get_message()["mention_everyone"]) == 1
    assert event.mentions[0].member_nickname == "群昵称"
    assert event.msg_elements[0].msg_elements[0].ark_data.fields["address"] == "地点"


@pytest.fixture
def bot():
    adapter = object.__new__(Adapter)
    adapter.qq_config = Config()
    return Bot(adapter, "test", BotInfo(id="test", secret="test"))


async def test_reply_to_nudge(bot, monkeypatch):
    monkeypatch.setattr(
        bot, "_get_authorization_header", AsyncMock(return_value="QQBot test")
    )
    bot.adapter.request = AsyncMock(return_value=Response(200, content="{}"))
    event = group_event(
        "GROUP_AT_MESSAGE_CREATE", message_type=104, nudge=nudge_data(True)
    )
    await bot.send(event, "收到")
    request = bot.adapter.request.await_args.args[0]
    assert request.url.path == "/v2/groups/group/messages"
    assert request.json["msg_id"] == "message"
    assert request.json["msg_seq"] == 1


async def test_duplicate_group_at_delivery(bot, monkeypatch):
    handle = AsyncMock()
    monkeypatch.setattr("nonebot.adapters.qq.bot.handle_event", handle)
    monkeypatch.setattr("nonebot.adapters.qq.bot.GROUP_AT_CACHE_SIZE", 2)
    for group, seq in [("a", 1), ("a", 1), ("a", 2), ("b", 1), ("a", 1)]:
        await bot.handle_event(
            group_event(
                "GROUP_AT_MESSAGE_CREATE",
                message_type=104,
                nudge=nudge_data(True),
                group_openid=group,
                msg_seq=seq,
            )
        )
    assert [
        (call.args[1].group_openid, call.args[1].msg_seq)
        for call in handle.await_args_list
    ] == [("a", 1), ("a", 2), ("b", 1), ("a", 1)]
