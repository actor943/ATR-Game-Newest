# -*- coding: utf-8 -*-
"""3D 台球插件声明：登记菜单项与路由。"""

from __future__ import annotations

import flet as ft

from core.registry import (
    GamePlugin, MenuItem, NavigateFn, RouteSpec, register_game,
)

from . import views


def _home(page: ft.Page, navigate: NavigateFn) -> ft.Control:
    return views.build_home(page, navigate)


def _play(page: ft.Page, navigate: NavigateFn) -> ft.Control:
    return views.build_play(page, navigate)


def _play_chinese8(page: ft.Page, navigate: NavigateFn) -> ft.Control:
    return views.build_room_chinese8(page, navigate)


register_game(GamePlugin(
    id="billiards3d",
    # 0.5：进入多人房间也能开 3D 台球，默认自由摆球（不进模式设置）
    players=2,
    online=True,
    menu_item=MenuItem(
        id="billiards3d",
        title="3D 台球",
        icon="🎱",
        description="开源 3D 台球：真实物理、多种规则，本地静态资源运行",
        available=True,
        home_path="/g/billiards3d",
        title_key="route.billiards3d",
        desc_key="route.billiards3d.desc",
    ),
    routes=[
        RouteSpec("/g/billiards3d", "3D 台球", _home,
                  title_key="route.billiards3d"),
        RouteSpec("/g/billiards3d/play", "3D 台球 · 对局", _play,
                  title_key="route.billiards3d.play"),
    ],
))

# 房间联机玩法：3D 中八。单独 game_id 让房间广播时带上规则，
# 两端按房间席位进入同一局，球位 / 击球 / 换手走上游事件通道。
register_game(GamePlugin(
    id="billiards3d_chinese8",
    players=2,
    online=True,
    menu_item=MenuItem(
        id="billiards3d_chinese8",
        title="3D 台球 · 中八",
        icon="🇨🇳",
        description="中式八球简化规则：未清台先打进 8 号球判负（不含指球定袋）",
        available=True,
        home_path="/g/billiards3d/chinese8/play",
        title_key="billiards3d.chinese8",
        desc_key="billiards3d.chinese8.desc",
        room_only=True,
    ),
    routes=[
        RouteSpec("/g/billiards3d/chinese8/play", "3D 台球 · 中八",
                  _play_chinese8, title_key="billiards3d.chinese8"),
    ],
))
