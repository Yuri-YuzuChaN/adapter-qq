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
    Menu,
    MenuItem,
    MessageCard,
    MessageMarkdown,
    Panel,
    PanelItem,
    SubMenuItem,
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


@pytest.mark.parametrize("extra", [{}, {"union_group_openid": "union"}])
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
