import hashlib
import json
from unittest.mock import AsyncMock

from nonebot.drivers import Response
import pytest

from nonebot.adapters.qq import Adapter, Bot, Message
from nonebot.adapters.qq.config import BotInfo, Config
from nonebot.adapters.qq.exception import ActionFailed
from nonebot.adapters.qq.message import MessageSegment
from nonebot.adapters.qq.models import (
    CardContent,
    Dispatch,
    GroupAction,
    InputNotify,
    Menu,
    MenuItem,
    MessageCard,
    MessageMarkdown,
    Panel,
    PanelItem,
    SubMenuItem,
    SuggestPrompt,
)


@pytest.fixture
def bot(monkeypatch):
    adapter = object.__new__(Adapter)
    adapter.qq_config = Config()
    bot = Bot(adapter, "test", BotInfo(id="test", secret="test"))
    monkeypatch.setattr(
        bot, "_get_authorization_header", AsyncMock(return_value="QQBot test")
    )
    return bot


async def test_upload_media_image(bot):
    data = b"image data"
    url = "https://cos.example/image?signature=abc%2Fdef"
    digest = hashlib.md5(data).hexdigest()
    prepare = {"upload_id": "upload", "presigned_url": url, "expires_in": 3600}
    result = {
        "image_id": "id",
        "url": "qqbot-media://image/v1/test",
        "ttl": 7776000,
        "preview_url": "https://cos.example/preview",
    }
    bot.adapter.request = AsyncMock(
        side_effect=[
            Response(200, content=json.dumps(prepare)),
            Response(200, headers={"etag": f'"{digest}"'}),
            Response(200, content=json.dumps(result)),
        ]
    )
    image = await bot.upload_media_image(
        file_name="pic.png", file_data=data, content_type="image/png"
    )
    assert image.url == result["url"]
    start, put, finish = [call.args[0] for call in bot.adapter.request.await_args_list]
    assert (start.method, start.url.path) == ("POST", "/v2/media-images/prepare")
    assert start.json == {
        "file_name": "pic.png",
        "file_size": len(data),
        "content_type": "image/png",
        "md5": digest,
        "sha1": hashlib.sha1(data).hexdigest(),
    }
    assert (put.method, str(put.url), put.content) == ("PUT", url, data)
    assert dict(put.headers) == {"Content-Type": "image/png"}
    assert (finish.method, finish.url.path) == ("POST", "/v2/media-images/complete")
    assert finish.json == {"upload_id": "upload", "md5": digest}


async def test_delete_missing_media_image(bot):
    bot.adapter.request = AsyncMock(
        return_value=Response(400, content='{"code":40035008}')
    )
    with pytest.raises(ActionFailed) as exc:
        await bot.delete_media_image(image_id="missing")
    assert exc.value.code == 40035008


@pytest.mark.parametrize("status", [200, 403])
async def test_media_image_requires_success_and_etag(bot, status):
    bot.adapter.request = AsyncMock(return_value=Response(status))
    with pytest.raises(ActionFailed):
        await bot.put_media_image(
            presigned_url="https://cos.example/upload",
            data=b"data",
            content_type="image/png",
        )


async def test_list_and_delete_media_images(bot):
    entry = {
        "image_id": "image",
        "url": "qqbot-media://image/v1/test",
        "file_name": "pic.png",
        "preview_url": "https://cos.example/preview",
        "created_at": 1,
        "expires_at": 2,
    }
    bot.adapter.request = AsyncMock(
        side_effect=[
            Response(
                200,
                content=json.dumps(
                    {"images": [entry], "total": 1, "next_cursor": "page+"}
                ),
            ),
            Response(200, content='{"images":[],"total":1,"next_cursor":""}'),
            Response(200, content="{}"),
        ]
    )
    first = await bot.get_media_images()
    last = await bot.get_media_images(cursor=first.next_cursor)
    assert last.next_cursor == ""
    await bot.delete_media_image(image_id=first.images[0].image_id)
    first_req, last_req, delete = [
        call.args[0] for call in bot.adapter.request.await_args_list
    ]
    assert (first_req.method, first_req.url.path_qs) == ("GET", "/v2/media-images")
    assert last_req.url.query["cursor"] == "page+"
    assert (delete.method, delete.url.path) == (
        "DELETE",
        "/v2/media-images/image/delete",
    )


@pytest.mark.parametrize("extra", [{}, {"union_openid": "union"}])
async def test_get_user_info(bot, extra):
    data = {
        "username": "昵称",
        "avatar": "https://example.com/avatar",
        "allow_proactive_msg": False,
        **extra,
    }
    bot.adapter.request = AsyncMock(
        return_value=Response(200, content=json.dumps(data))
    )
    result = await bot.get_user_info(user_openid="user")
    request = bot.adapter.request.await_args.args[0]
    assert (request.method, request.url.path) == ("GET", "/v2/users/user/info")
    assert result.union_openid == extra.get("union_openid")
    assert result.allow_proactive_msg is False


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {
            "union_group_openid": "union",
            "owner_openid": "owner",
            "owner_union_openid": "owner_union",
        },
    ],
)
async def test_get_group_info(bot, extra):
    data = {
        "group_openid": "group",
        "group_name": "群名",
        "group_finger_memo": "",
        "group_class_text": "",
        "group_tags": [],
        "group_member_num": 3,
        **extra,
    }
    bot.adapter.request = AsyncMock(
        return_value=Response(200, content=json.dumps(data))
    )
    result = await bot.get_group_info(group_id="group")
    request = bot.adapter.request.await_args.args[0]
    assert (request.method, request.url.path) == ("GET", "/v2/groups/group/info")
    assert result.union_group_openid == extra.get("union_group_openid")
    assert result.owner_openid == extra.get("owner_openid")
    assert result.owner_union_openid == extra.get("owner_union_openid")


@pytest.mark.parametrize("verify", [None, False, True])
async def test_markdown_image_verification(bot, verify):
    bot.adapter.request = AsyncMock(return_value=Response(200, content="{}"))
    message = MessageSegment.markdown(
        MessageMarkdown(content="image", force_verify_image_resource=verify)
    )
    await bot.send_to_c2c("user", message)
    await bot.send_to_group("group", message)
    expected = {"content": "image"}
    if verify is not None:
        expected["force_verify_image_resource"] = verify
    for call in bot.adapter.request.await_args_list:
        assert call.args[0].json["msg_type"] == 2
        assert call.args[0].json["markdown"] == expected


async def test_join_approval_strategy_lifecycle(bot):
    timestamp = "2027-08-05T15:30:16+08:00"
    created = {"strategy_id": "st_1", "is_enable": "on", "expire_at": timestamp}
    listed = {
        **created,
        "group_ids": ["10****499"],
        "whitelist_user_count": 0,
        "created_at": timestamp,
        "updated_at": timestamp,
    }
    responses = [
        created,
        {"strategies": [listed], "next_cursor": ""},
        {"is_enable": "off", "expire_at": timestamp},
        {"strategy_id": "st_1", "whitelist_user_count": 1, "updated_at": timestamp},
        {},
        {},
    ]
    bot.adapter.request = AsyncMock(
        side_effect=[Response(200, content=json.dumps(data)) for data in responses]
    )
    strategy = await bot.post_join_approval_strategy(group_ids=[12345])
    page = await bot.get_join_approval_strategies(cursor="page+", limit=5)
    assert page.strategies[0].group_ids == ["10****499"]
    assert page.next_cursor == ""
    updated = await bot.patch_join_approval_strategy(
        strategy_id=strategy.strategy_id,
        is_enable="off",
        group_action=GroupAction(op="add", group_ids=[67890]),
    )
    assert updated.is_enable == "off"
    whitelist = await bot.set_join_approval_strategy_whitelist(
        strategy_id=strategy.strategy_id, op="add", whitelist_users=["1234567"]
    )
    assert whitelist.whitelist_user_count == 1
    await bot.execute_join_approval_strategy(strategy_id=strategy.strategy_id)
    await bot.delete_join_approval_strategy(strategy_id=strategy.strategy_id)

    root = "/v2/groups/join_approval_strategy"
    requests = [call.args[0] for call in bot.adapter.request.await_args_list]
    assert [(r.method, r.url.path, r.json) for r in requests] == [
        ("POST", root, {"group_ids": [12345]}),
        ("GET", root, None),
        (
            "PATCH",
            f"{root}/st_1",
            {"is_enable": "off", "group_action": {"op": "add", "group_ids": [67890]}},
        ),
        (
            "POST",
            f"{root}/st_1/whitelist_users",
            {"op": "add", "whitelist_users": ["1234567"]},
        ),
        ("POST", f"{root}/st_1/execute", {}),
        ("DELETE", f"{root}/st_1", None),
    ]
    assert dict(requests[1].url.query) == {"cursor": "page+", "limit": "5"}


async def test_menu_and_share_link(bot):
    menu = Menu(
        items=[
            MenuItem(
                type="menu",
                name="帮助",
                sub_menu_items=[
                    SubMenuItem(type="send_message", name="说明", send_message="/help")
                ],
            )
        ]
    )
    bot.adapter.request = AsyncMock(
        side_effect=[
            Response(200, content='{"version":0}'),
            Response(200, content='{"version":1}'),
            Response(200, content='{"data":{"url":"https://example.org/share"}}'),
        ]
    )
    assert (await bot.get_menu()).menu is None
    assert (await bot.put_menu(menu=menu)).version == 1
    assert (await bot.generate_url_link(callback_data="source")).data.url.endswith(
        "/share"
    )
    get, put, share = [call.args[0] for call in bot.adapter.request.await_args_list]
    assert (get.method, get.url.path) == ("GET", "/v2/menu")
    assert (put.method, put.url.path) == ("PUT", "/v2/menu")
    assert put.json["menu"]["items"][0]["sub_menu_items"] == [
        {"type": "send_message", "name": "说明", "send_message": "/help"}
    ]
    assert (share.method, share.url.path, share.json) == (
        "POST",
        "/v2/generate_url_link",
        {"callback_data": "source"},
    )


async def test_panel_lifecycle(bot):
    item = {"name": "签到", "type": "command", "only_admin": False}
    panel = Panel(items=[PanelItem(**item)])
    record = {
        "panel_id": "p",
        "scope": "group",
        "target_type": "specific",
        "version": 1,
        "panel": {"items": [item]},
    }
    responses = [
        {"panel_id": "p"},
        {"records": [record], "next_cursor": "", "is_end": True},
        {**record, "group_openids": ["g"]},
        {"version": 2},
        {},
        {},
    ]
    bot.adapter.request = AsyncMock(
        side_effect=[Response(200, content=json.dumps(r)) for r in responses]
    )
    created = await bot.post_panel(
        scope="group", panel=panel, target_type="specific", group_openids=["g"]
    )
    page = await bot.get_panels(scope="group", cursor="next+", limit=5)
    assert page.records[0].panel_id == created.panel_id
    assert (await bot.get_panel(panel_id="p")).group_openids == ["g"]
    assert (await bot.put_panel(panel_id="p", panel=panel)).version == 2
    await bot.put_panel_target(panel_id="p", op="del", group_openids=["g"])
    await bot.delete_panel(panel_id="p")
    requests = [call.args[0] for call in bot.adapter.request.await_args_list]
    assert [(r.method, r.url.path, r.json) for r in requests] == [
        (
            "POST",
            "/v2/panels",
            {
                "scope": "group",
                "target_type": "specific",
                "group_openids": ["g"],
                "panel": {"items": [item]},
            },
        ),
        ("GET", "/v2/panels", None),
        ("GET", "/v2/panels/p", None),
        ("PUT", "/v2/panels/p", {"panel": {"items": [item]}}),
        ("PUT", "/v2/panels/p/target", {"op": "del", "group_openids": ["g"]}),
        ("DELETE", "/v2/panels/p", None),
    ]
    assert dict(requests[1].url.query) == {
        "scope": "group",
        "cursor": "next+",
        "limit": "5",
    }


async def test_send_card_and_private_group_reply(bot):
    event = Adapter.payload_to_event(
        Dispatch(
            opcode=0,
            type="GROUP_AT_MESSAGE_CREATE",
            data={
                "id": "msg",
                "content": "hello",
                "timestamp": "2026-11-17T12:00:00+08:00",
                "group_openid": "group",
                "author": {
                    "id": "user",
                    "member_openid": "user",
                    "member_role": "member",
                    "bot": False,
                },
            },
        )
    )
    content = {
        "title": "标题",
        "description": "说明",
        "url": "https://example.org",
        "pic_url": "https://example.org/pic",
    }
    card = MessageSegment.card(MessageCard(content=CardContent(**content)))
    bot.adapter.request = AsyncMock(return_value=Response(200, content="{}"))
    await bot.send(event, card)
    await bot.send(event, card, private=True)
    requests = [call.args[0] for call in bot.adapter.request.await_args_list]
    assert [(r.url.path, r.json["msg_seq"]) for r in requests] == [
        ("/v2/groups/group/messages", 1),
        ("/v2/users/user/messages", 2),
    ]
    for request in requests:
        assert request.json["msg_type"] == 8
        assert request.json["msg_id"] == "msg"
        assert request.json["card"] == {"type": "tuwen", "content": content}

    await bot.send(event, "私聊回复", private=True, suggest_prompt=["继续"])
    private = bot.adapter.request.await_args.args[0]
    assert private.url.path == "/v2/users/user/messages"
    assert private.json["msg_seq"] == 3
    assert private.json["suggest_prompt"] == [{"text": "继续"}]


async def test_group_mention_everyone(bot):
    bot.adapter.request = AsyncMock(return_value=Response(200, content="{}"))
    text = "通知 <qqbot-at-everyone />"
    await bot.send_to_group("group", Message(text))
    await bot.send_to_group("group", MessageSegment.markdown(text))
    plain, markdown = [
        call.args[0].json for call in bot.adapter.request.await_args_list
    ]
    assert plain["content"] == markdown["markdown"]["content"] == text
    assert str(MessageSegment.mention_everyone()) == "@everyone"


@pytest.mark.parametrize("code", [40064009, 40064010])
async def test_group_recall_error(bot, code):
    bot.adapter.request = AsyncMock(
        return_value=Response(400, content=json.dumps({"code": code}))
    )
    with pytest.raises(ActionFailed) as exc:
        await bot.delete_group_message(group_openid="group", message_id="msg")
    assert exc.value.code == code


async def test_group_announces(bot):
    item = {
        "content": "须知",
        "publish_time": "2026-12-03T16:20:34+08:00",
        "pinned": False,
        "publisher_openid": "member",
        "publisher_name": "群主",
        "read_count": 0,
        "images": [],
        "type": "instruction",
    }
    announcement = {
        **item,
        "type": "announcement",
        "pinned": True,
        "images": ["https://example.com/pic"],
    }
    bot.adapter.request = AsyncMock(
        side_effect=[
            Response(
                200,
                content=json.dumps(
                    {"announces": [item, announcement], "next_cursor": "next+/="}
                ),
            ),
            Response(200, content='{"announces":[],"next_cursor":""}'),
        ]
    )
    page = await bot.get_group_announces(group_openid="g")
    assert page.announces[0].type == "instruction"
    assert page.announces[0].publish_time.year == 2026
    assert page.announces[1].images == announcement["images"]
    last = await bot.get_group_announces(
        group_openid="g", cursor=page.next_cursor, limit=10
    )
    assert not last.next_cursor
    first, second = [call.args[0] for call in bot.adapter.request.await_args_list]
    assert (first.method, first.url.path_qs) == ("GET", "/v2/groups/g/announces")
    assert dict(second.url.query) == {"cursor": "next+/=", "limit": "10"}


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {
            "admin_permissions": [
                {"permission": "at_all_members", "group_authorized": False}
            ]
        },
    ],
)
async def test_group_bot_permissions(bot, extra):
    data = {
        "member_openid": "bot",
        "joined_at": "2026-12-03T16:20:34+08:00",
        "allow_proactive_msg": True,
        "recv_msg_setting": "all",
        "member_role": "admin",
        **extra,
    }
    bot.adapter.request = AsyncMock(
        return_value=Response(200, content=json.dumps(data))
    )
    state = await bot.get_group_bot_state(group_id="g")
    if extra:
        assert state.admin_permissions[0].permission == "at_all_members"
        assert state.admin_permissions[0].group_authorized is False
    else:
        assert state.admin_permissions is None


async def test_reply_to_group_scope_change(bot):
    event = Adapter.payload_to_event(
        Dispatch(
            type="GROUP_BOT_RECV_SCOPE_CHANGE",
            id="change",
            data={
                "timestamp": 1796119332,
                "group_openid": "g",
                "bot_openid": "bot",
                "op_member_openid": "op",
                "recv_msg_setting": "all",
                "previous_recv_msg_setting": "only_mention",
            },
        )
    )
    bot.adapter.request = AsyncMock(
        return_value=Response(200, content='{"id":"reply"}')
    )
    await bot.send(event, "已开启")
    request = bot.adapter.request.await_args.args[0]
    assert request.url.path == "/v2/groups/g/messages"
    assert request.json["event_id"] == "change"
    assert "msg_id" not in request.json


async def test_c2c_suggestions(bot):
    event = Adapter.payload_to_event(
        Dispatch(
            type="C2C_MESSAGE_CREATE",
            data={
                "id": "msg",
                "content": "test",
                "timestamp": "2026-12-18T00:00:00+08:00",
                "author": {"id": "legacy", "user_openid": "user"},
            },
        )
    )
    bot.adapter.request = AsyncMock(return_value=Response(200, content="{}"))
    await bot.send(
        event, "请选择", suggest_prompt=["一", SuggestPrompt(text="二"), "三"]
    )
    await bot.send_to_c2c(
        "user", MessageSegment.markdown("正文") + MessageSegment.suggest_prompt("继续")
    )
    await bot.post_c2c_messages(
        openid="user", msg_type=6, input_notify=InputNotify(input_second=10)
    )
    text, md, notify = [
        call.args[0].json for call in bot.adapter.request.await_args_list
    ]
    assert (
        bot.adapter.request.await_args_list[0].args[0].url.path
        == "/v2/users/user/messages"
    )
    assert text["msg_id"] == "msg"
    assert text["msg_type"] == 0
    assert text["content"] == "请选择"
    assert text["suggest_prompt"] == [{"text": s} for s in "一二三"]
    assert md["msg_type"] == 2
    assert md["suggest_prompt"] == [{"text": "继续"}]
    assert "content" not in md
    assert notify["input_notify"] == {"input_type": 1, "input_second": 10}
    assert "suggest_prompt" not in notify


@pytest.mark.parametrize(
    "prompts", [[], [""], [" "], ["字" * 21], ["1", "2", "3", "4"]]
)
async def test_invalid_suggestions(bot, prompts):
    bot.adapter.request = AsyncMock()
    with pytest.raises(ValueError, match="自动建议"):
        await bot.send_to_c2c("user", "正文", suggest_prompt=prompts)
    bot.adapter.request.assert_not_awaited()


async def test_invalid_suggestion_target(bot):
    bot.adapter.request = AsyncMock()
    with pytest.raises(ValueError, match="自动建议"):
        await bot.send_to_group("g", "正文" + MessageSegment.suggest_prompt("继续"))
    with pytest.raises(ValueError, match="自动建议"):
        await bot.post_c2c_messages(openid="user", msg_type=7, suggest_prompt=["继续"])
    with pytest.raises(ValueError, match="input_state"):
        await bot.post_c2c_stream_messages(
            openid="user", input_state=10, suggest_prompt=["继续"]
        )
    bot.adapter.request.assert_not_awaited()


async def test_c2c_stream_messages(bot):
    bot.adapter.request = AsyncMock(
        return_value=Response(
            200,
            content='{"id":"stream","remain_msg_len":0,"ext_info":{"ref_idx":"ref"}}',
        )
    )
    start = await bot.post_c2c_stream_messages(
        openid="u",
        input_mode="replace",
        input_state=1,
        index=0,
        content_type="markdown",
        content_raw="正文",
        msg_id="msg",
        msg_seq=1,
    )
    assert start.ext_info.ref_idx == "ref"
    assert start.remain_msg_len == 0
    await bot.post_c2c_stream_messages(
        openid="u",
        input_mode="append",
        input_state=20,
        index=1,
        content_type="markdown",
        content_raw="",
        msg_id="msg",
        msg_seq=2,
        stream_msg_id=start.id,
        suggest_prompt=["字" * 20],
    )
    first, last = [call.args[0] for call in bot.adapter.request.await_args_list]
    assert (first.method, first.url.path) == ("POST", "/v2/users/u/stream_messages")
    assert first.json == {
        "input_mode": "replace",
        "input_state": 1,
        "index": 0,
        "content_type": "markdown",
        "content_raw": "正文",
        "msg_id": "msg",
        "msg_seq": 1,
    }
    assert last.json["stream_msg_id"] == "stream"
    assert last.json["content_raw"] == ""
    assert last.json["suggest_prompt"] == [{"text": "字" * 20}]


async def test_token_refresh_once(bot):
    bot._get_authorization_header.side_effect = ["QQBot old", "QQBot new"]
    bot.adapter.request = AsyncMock(
        side_effect=[
            Response(400, content='{"err_code":40011027}'),
            Response(401, content='{"code":40011027}'),
        ]
    )
    with pytest.raises(ActionFailed) as exc:
        await bot.get_group_info(group_id="g")
    assert exc.value.code == 40011027
    assert bot.adapter.request.await_count == 2
    assert (
        bot.adapter.request.await_args.args[0].headers["Authorization"] == "QQBot new"
    )


async def test_retry_preserves_message_sequence(bot, monkeypatch):
    sleep = AsyncMock()
    monkeypatch.setattr("nonebot.adapters.qq.bot.asyncio.sleep", sleep)
    bot.adapter.request = AsyncMock(
        side_effect=[
            Response(500, content='{"err_code":50035001}'),
            Response(500, content='{"code":50035001}'),
            Response(200, content='{"id":"reply"}'),
        ]
    )
    result = await bot.send_to_c2c("u", "hello", msg_id="msg", msg_seq=4)
    assert result.id == "reply"
    assert sleep.await_count == 2
    for i, call in enumerate(sleep.await_args_list):
        assert 2**i <= call.args[0] < 2**i + 1
    for call in bot.adapter.request.await_args_list:
        assert call.args[0].json["msg_id"] == "msg"
        assert call.args[0].json["msg_seq"] == 4


@pytest.mark.parametrize(
    ("status", "code", "attempts"),
    [
        (500, 50000000, 4),
        (500, 59999999, 4),
        (400, 40011028, 1),
        (401, 40011036, 1),
        (429, 50035001, 1),
        (500, 60000000, 1),
    ],
)
async def test_retry_limits(bot, monkeypatch, status, code, attempts):
    monkeypatch.setattr("nonebot.adapters.qq.bot.asyncio.sleep", AsyncMock())
    bot.adapter.request = AsyncMock(
        return_value=Response(status, content=json.dumps({"err_code": code}))
    )
    with pytest.raises(ActionFailed) as exc:
        await bot.get_group_info(group_id="g")
    assert exc.value.code == code
    assert bot.adapter.request.await_count == attempts


async def test_no_retry_without_message_id(bot):
    bot.adapter.request = AsyncMock(
        return_value=Response(500, content='{"err_code":50035001}')
    )
    with pytest.raises(ActionFailed):
        await bot.send_to_group("g", "hello")
    bot.adapter.request.assert_awaited_once()


@pytest.mark.parametrize("kind", ["c2c", "group"])
@pytest.mark.parametrize("code", [50095001, 40093001])
async def test_upload_part_retry(bot, monkeypatch, kind, code):
    monkeypatch.setattr("nonebot.adapters.qq.bot.asyncio.sleep", AsyncMock())
    bot.adapter.request = AsyncMock(
        side_effect=[
            Response(200),
            Response(400, content=json.dumps({"err_code": code})),
            Response(204),
        ]
    )
    upload = bot._group_upload_part if kind == "group" else bot._c2c_upload_part
    args = ("target", "upload", 0, "https://cos.example/part", b"data")
    if code == 40093001:
        with pytest.raises(ActionFailed) as exc:
            await upload(*args)
        assert exc.value.code == code
        assert bot.adapter.request.await_count == 2
    else:
        await upload(*args)
        put, first, retry = [
            call.args[0] for call in bot.adapter.request.await_args_list
        ]
        assert put.method == "PUT"
        assert first.url.path.endswith("/upload_part_finish")
        assert first.json == retry.json


async def test_wakeup_and_input_notify(bot):
    bot.adapter.request = AsyncMock(return_value=Response(200, content="{}"))
    await bot.send_to_c2c("user", "提醒", is_wakeup=True)
    assert bot.adapter.request.await_args.args[0].json["is_wakeup"] is True
    with pytest.raises(ValueError, match="召回"):
        await bot.send_to_c2c("user", "提醒", is_wakeup=True, msg_id="msg")
    with pytest.raises(ValueError, match="msg_type"):
        await bot.post_c2c_messages(
            openid="user", msg_type=0, input_notify=InputNotify()
        )
    bot.adapter.request.assert_awaited_once()
