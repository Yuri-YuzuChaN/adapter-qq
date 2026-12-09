from datetime import datetime
from typing import Literal, TypeAlias

from pydantic import BaseModel, Field


class MenuSwitch(BaseModel):
    switch_id: str
    default: bool | None = None


class SubMenuItem(BaseModel):
    name: str
    type: Literal["send_message", "link"]
    send_message: str | None = None
    link: str | None = None


class MenuItem(BaseModel):
    name: str
    type: Literal["switch", "send_message", "link", "menu"]
    send_message: str | None = None
    link: str | None = None
    switch: MenuSwitch | None = None
    sub_menu_items: list[SubMenuItem] | None = None


class Menu(BaseModel):
    items: list[MenuItem] = Field(default_factory=list)


class ConfigVersion(BaseModel):
    version: int


class GetMenuReturn(ConfigVersion):
    menu: Menu | None = None


PanelScope: TypeAlias = Literal["c2c", "group", "channel", "dm"]
PanelTargetType: TypeAlias = Literal["all", "specific"]


class PanelItem(BaseModel):
    type: Literal["command", "link"]
    name: str
    desc: str | None = None
    only_admin: bool | None = None
    link: str | None = None


class Panel(BaseModel):
    items: list[PanelItem] = Field(default_factory=list)
    remark: str | None = None
    version: int | None = None


class PostPanelReturn(BaseModel):
    panel_id: str


class PanelRecord(PostPanelReturn):
    scope: PanelScope
    target_type: PanelTargetType
    panel: Panel
    version: int
    created_at: datetime | None = None
    updated_at: datetime | None = None


class GetPanelReturn(PanelRecord):
    user_openids: list[str] | None = None
    group_openids: list[str] | None = None


class GetPanelsReturn(BaseModel):
    records: list[PanelRecord]
    next_cursor: str
    is_end: bool


__all__ = [
    "ConfigVersion",
    "GetMenuReturn",
    "GetPanelReturn",
    "GetPanelsReturn",
    "Menu",
    "MenuItem",
    "MenuSwitch",
    "Panel",
    "PanelItem",
    "PanelRecord",
    "PanelScope",
    "PanelTargetType",
    "PostPanelReturn",
    "SubMenuItem",
]
