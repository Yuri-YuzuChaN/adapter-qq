<p align="center">
  <a href="https://nonebot.dev/"><img src="https://raw.githubusercontent.com/nonebot/adapter-qq/master/assets/logo.png" width="200" height="200" alt="nonebot-adapter-qq"></a>
</p>

<div align="center">

# NoneBot-Adapter-QQ

_✨ QQ 协议适配 ✨_

</div>

## 配置

修改 NoneBot 配置文件 `.env` 或者 `.env.*`。

### Driver

如果使用 WebSocket 连接方式，请参考 [driver](https://nonebot.dev/docs/appendices/config#driver) 配置项，添加 `HTTPClient` 和 `WebSocketClient` 支持。如：

```dotenv
DRIVER=~httpx+~websockets
DRIVER=~aiohttp
```

如果使用 WebHook 连接方式，则添加 `ASGIServer` 支持。如：

```dotenv
DRIVER=~fastapi
```

### QQ_IS_SANDBOX

是否为沙盒模式，默认为 `False`。

```dotenv
QQ_IS_SANDBOX=true
```

### QQ_BOTS

配置机器人帐号 `id` `secret`，intent 需要根据机器人类型以及需要的事件进行配置。

#### Webhook / WebSocket

通过配置项 `use_websocket` 来选择是否启用 WebSocket 连接，当前默认为 `True`。如果关闭 WebSocket 连接方式，则可以通过 WebHook 方式来连接机器人，请在 QQ 开放平台中配置机器人回调地址：`https://host:port/qq/webhook`。

#### Intent

Intent 仅对 WebSocket 连接方式生效。以下为所有 Intent 配置项以及默认值：

```jsonc
{
  // 频道事件
  "guilds": true,
  // 频道成员事件
  "guild_members": true,
  // 频道消息事件
  "guild_messages": false,
  // 频道消息表态事件
  "guild_message_reactions": true,
  // 频道私信事件
  "direct_message": false,
  // 频道公域论坛事件
  "open_forum_event": false,
  // 频道音频或直播成员事件
  "audio_live_member": false,
  // 群成员变更事件
  "group_members": false,
  // 私聊与群聊消息、机器人主动消息开关、接收范围、群成员角色和管理员权限变更事件
  "c2c_group_at_messages": false,
  // 互动事件
  "interaction": false,
  // 频道消息审核事件
  "message_audit": true,
  // 频道私域论坛事件
  "forum_event": false,
  // 频道音频操作事件
  "audio_action": false,
  // 频道@机器人消息事件
  "at_messages": true
}
```

#### 示例

私域频道机器人示例

```dotenv
QQ_BOTS='
[
  {
    "id": "xxx",
    "secret": "xxx",
    "intent": {
      "guild_messages": true,
      "at_messages": false
    },
    "use_websocket": false
  }
]
'
```

公域群机器人示例

```dotenv
QQ_BOTS='
[
  {
    "id": "xxx",
    "secret": "xxx",
    "intent": {
      "c2c_group_at_messages": true,
      "group_members": true
    },
    "use_websocket": false
  }
]
'
```

## 群聊和单聊接口

### 群公告与权限

使用 WebSocket 时，开启 `intent.c2c_group_at_messages` 即可接收以下四类事件。使用 Webhook 时，请在 QQ 开放平台订阅相应事件。

| 事件类 | 变更内容 |
| --- | --- |
| `GroupBotProactiveMsgChangeEvent` | 主动消息开关 |
| `GroupBotRecvScopeChangeEvent` | 接收消息范围，替代已下线的 `GROUP_MSG_RECEIVE` 和 `GROUP_MSG_REJECT` |
| `GroupMemberRoleChangeEvent` | 群成员角色和当前管理员权限快照 |
| `GroupBotPermissionChangeEvent` | 本次调整的管理员权限项 |

```python
page = await bot.get_group_announces(group_openid=group_openid, limit=10)
if page.next_cursor:
    next_page = await bot.get_group_announces(
        group_openid=group_openid, cursor=page.next_cursor, limit=10
    )

info = await bot.get_group_info(group_id=group_openid)
state = await bot.get_group_bot_state(group_id=group_openid)
```

首页的 `page.announces` 可能包含入群须知（`type="instruction"`）。群主标识见 `info.owner_openid` 和 `info.owner_union_openid`，机器人管理员权限见 `state.admin_permissions`。

### 群戳一戳

QQ 通过 [群消息](https://bot.q.qq.com/wiki/develop/api-v2/autogen/event/group_message_create.html) 和 [群 @ 消息](https://bot.q.qq.com/wiki/develop/api-v2/autogen/event/group_at_message_create.html) 下发戳一戳，消息类型为 `104`。两种来源都可以用 `GroupNudgeEvent` 匹配。只想接收戳当前机器人的消息时，加上 `to_me()`。

```python
from nonebot import on_message
from nonebot.adapters.qq import GroupNudgeEvent
from nonebot.rule import is_type, to_me

nudge = on_message(rule=is_type(GroupNudgeEvent) & to_me())


@nudge.handle()
async def _(event: GroupNudgeEvent):
    sender = event.nudge.from_
    name = sender.member_nickname or sender.member_openid
    await nudge.finish(f"收到 {name} 的{event.nudge.action}！")
```

- `event.nudge.from_` 和 `event.nudge.to` 分别是发起者和接收者，`event.nudge.to.is_you` 表示接收者是否为当前机器人。原始文案保存在 `event.content`。
- `GroupAtNudgeEvent` 同时属于 `GroupAtMessageCreateEvent` 和 `GroupNudgeEvent`，现有群消息处理器仍然生效。普通消息的 `event.nudge` 为 `None`。
- 对群 @ 消息，每个机器人实例按群、消息 ID 和 `msg_seq` 记录最近 1024 条，用于过滤重复推送。未提供序号时按群和消息 ID 判断。

### 语音附件

`content_type="voice"` 的附件解析为 `audio` 消息段。可通过 `event.attachments` 或消息段的 `data` 获取原始地址 `url`、转换后的 `voice_wav_url` 和语音识别参考文本 `asr_refer_text`。后两项可能缺省。

### 单聊自动建议

文本和 Markdown 消息支持最多 3 条建议，每条 1 至 20 个字符。以下两种写法任选其一。

```python
from nonebot.adapters.qq import MessageSegment

await bot.send(event, "请选择", suggest_prompt=["查看帮助", "继续"])

message = MessageSegment.markdown("**请选择**") + MessageSegment.suggest_prompt(
    "查看帮助", "继续"
)
await bot.send(event, message)
```

流式回复从第 0 片开始。需要自动建议时，跳过状态 10，在状态 20 的结束片中发送建议。

```python
first = await bot.post_c2c_stream_messages(
    openid=event.author.user_openid,
    msg_id=event.id,
    msg_seq=1,
    input_state=1,
    index=0,
    input_mode="append",
    content_type="markdown",
    content_raw="**查询完成**",
)
await bot.post_c2c_stream_messages(
    openid=event.author.user_openid,
    msg_id=event.id,
    msg_seq=2,
    stream_msg_id=first.id,
    input_state=20,
    index=1,
    content_type="markdown",
    content_raw="",
    suggest_prompt=["继续查询"],
)
```

### OpenAPI 重试

适配器优先读取响应中的 `err_code`，兼容旧字段 `code`。收到 `40011027` 时最多刷新一次凭证。对 `50000000` 至 `59999999` 的服务端错误，仅自动重试幂等请求、分片确认和带 `msg_id` 的消息发送请求，使用指数退避和随机抖动。每次调用合计最多重试 3 次，重试消息时沿用原有 `msg_id` 和 `msg_seq`。

遇到限频、其他业务错误或网络异常时，适配器向调用方抛出异常。分片确认不再单独重试 `40093001`。详见[官方 API 调用指南](https://bot.q.qq.com/wiki/develop/api-v2/dev-prepare/api-call-guide.html)。
