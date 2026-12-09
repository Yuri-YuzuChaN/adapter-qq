import pytest

from nonebot.adapters.qq import Adapter
from nonebot.adapters.qq.event import C2CMessageCreateEvent, GroupMessageCreateEvent
from nonebot.adapters.qq.models import Dispatch


def test_message_profiles():
    message = {
        "id": "msg",
        "content": "hello",
        "timestamp": "2026-11-16T10:00:00+08:00",
        "message_type": 3,
        "ark_data": {
            "ark_type": "picture",
            "fields": {"preview": "https://example.org/pic"},
        },
    }
    profile = {
        "id": "user",
        "username": "昵称",
        "avatar": "https://example.com/avatar",
        "bot": False,
    }
    direct = Adapter.payload_to_event(
        Dispatch(
            opcode=0,
            type="C2C_MESSAGE_CREATE",
            data={**message, "author": {**profile, "user_openid": "user"}},
        )
    )
    assert isinstance(direct, C2CMessageCreateEvent)
    assert direct.author.avatar == profile["avatar"]
    assert direct.author.username == profile["username"]
    assert direct.ark_data.ark_type == "picture"
    member = {
        **profile,
        "member_openid": "user",
        "member_role": "admin",
        "member_nickname": "群昵称",
    }
    group = Adapter.payload_to_event(
        Dispatch(
            opcode=0,
            type="GROUP_MESSAGE_CREATE",
            data={
                **message,
                "author": member,
                "group_openid": "group",
                "union_group_openid": "union",
                "mentions": [{**member, "is_you": False, "scope": "single"}],
            },
        )
    )
    assert isinstance(group, GroupMessageCreateEvent)
    assert group.union_group_openid == "union"
    assert group.author.avatar == profile["avatar"]
    assert group.author.member_nickname == "群昵称"
    assert group.ark_data.fields == {"preview": "https://example.org/pic"}
    assert group.mentions[0].member_nickname == "群昵称"
    assert group.get_session_id() == "group_group_user"


@pytest.mark.parametrize(
    "event_type",
    ["GROUP_ADD_ROBOT", "GROUP_DEL_ROBOT", "GROUP_MEMBER_ADD", "GROUP_MEMBER_REMOVE"],
)
def test_group_notice_union_openid(event_type):
    event = Adapter.payload_to_event(
        Dispatch(
            opcode=0,
            type=event_type,
            data={
                "timestamp": "2026-11-16T10:00:00+08:00",
                "group_openid": "group",
                "union_group_openid": "union",
                "member_openid": "member",
                "op_member_openid": "member",
            },
        )
    )
    assert event.union_group_openid == "union"
