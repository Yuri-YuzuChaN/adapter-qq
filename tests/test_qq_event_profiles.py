import pytest

from nonebot.adapters.qq import (
    Adapter,
    GroupBotPermissionChangeEvent,
    GroupBotProactiveMsgChangeEvent,
    GroupBotRecvScopeChangeEvent,
    GroupMemberRoleChangeEvent,
)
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


@pytest.mark.parametrize(
    ("event_class", "fields"),
    [
        (
            GroupBotProactiveMsgChangeEvent,
            {"allow_proactive_msg": False, "previous_allow_proactive_msg": True},
        ),
        (
            GroupBotRecvScopeChangeEvent,
            {
                "recv_msg_setting": "mention_and_context",
                "previous_recv_msg_setting": "all",
            },
        ),
        (
            GroupBotPermissionChangeEvent,
            {
                "changes": [
                    {"permission": "remove_member", "enabled": True},
                    {"permission": "recall_others_message", "enabled": False},
                ]
            },
        ),
    ],
)
def test_group_bot_changes(event_class, fields):
    event = Adapter.payload_to_event(
        Dispatch(
            type=event_class.__type__.value,
            id="id",
            data={
                "timestamp": 1796119332,
                "group_openid": "g",
                "bot_openid": "bot",
                "op_member_openid": "op",
                **fields,
            },
        )
    )
    assert isinstance(event, event_class)
    assert event.get_type() == "notice"
    assert event.event_id == "id"
    assert event.get_user_id() == "op"
    assert event.get_session_id() == "group_g_op"
    if isinstance(event, GroupBotPermissionChangeEvent):
        assert event.changes[0].permission == "remove_member"
        assert event.changes[1].enabled is False
    elif isinstance(event, GroupBotProactiveMsgChangeEvent):
        assert event.previous_allow_proactive_msg is True
        assert event.allow_proactive_msg is False
    else:
        assert event.recv_msg_setting == "mention_and_context"


@pytest.mark.parametrize(
    "extra",
    [
        {},
        {"admin_permissions": []},
        {
            "admin_permissions": [
                {"permission": "at_all_members", "group_authorized": True}
            ]
        },
    ],
)
def test_group_member_role_change(extra):
    event = Adapter.payload_to_event(
        Dispatch(
            type="GROUP_MEMBER_ROLE_CHANGE",
            data={
                "timestamp": 1796119332,
                "group_openid": "g",
                "member_openid": "member",
                "op_member_openid": "op",
                "member_role": "admin",
                "previous_member_role": "member",
                **extra,
            },
        )
    )
    assert isinstance(event, GroupMemberRoleChangeEvent)
    assert event.get_user_id() == "member"
    assert event.get_session_id() == "group_g_member"
    assert event.op_member_openid == "op"
    if extra.get("admin_permissions"):
        assert event.admin_permissions[0].group_authorized
    else:
        assert not event.admin_permissions
