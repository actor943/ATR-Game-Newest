# -*- coding: utf-8 -*-
"""3D 台球插件自检：资源目录、两条渲染路径依赖、本地服务与 URL。"""

from __future__ import annotations

import urllib.request
from types import SimpleNamespace

import webview
from flet_webview import WebView

from core import registry

from . import geometry, standalone, views
from .local_server import (
    ensure_bridge, ensure_bridge_port, game_url, site_root,
)


def _run() -> None:
    assert callable(webview.create_window)
    assert callable(standalone.main)
    assert callable(WebView.load_file)
    root = site_root()
    assert (root / "index.html").is_file()
    assert (root / "index.js").is_file()
    assert (root / "three_core.js").is_file()
    # 0.5：移除 Anon 胶囊 + 默认中文 / 游戏内语言切换
    assert (root / "atr-overrides.css").is_file()
    assert (root / "atr_i18n.js").is_file()
    assert (root / "atr_chinese8.js").is_file()
    assert (root / "atr_hotseat.js").is_file()
    # 0.5：结束态必须按中八身份重建对局，不能用继承来的 eightball
    bundle = (root / "index.js").read_text(encoding="utf-8", errors="replace")
    assert 'presentGameEnd(this.container,"chinese8"' in bundle
    assert "data-notification-url" in bundle
    assert "__atrSession" in bundle  # 联机 HUD 读取席位 / 球组
    chinese8 = next(g for g in views._GAMES if g[0] == "chinese8")
    assert chinese8[1] == "ruletype=chinese8"  # 重建后的 rulefactory 分支
    # 0.5：房间专用的「3D 中八」入口
    assert views._CHINESE8_PARAMS == "ruletype=chinese8"
    assert registry.game_online("billiards3d_chinese8")
    assert registry.game_players("billiards3d_chinese8") == 2
    assert registry.get_route("/g/billiards3d/chinese8/play") is not None
    room_item = next(i for i in registry.menu_items()
                     if i.id == "billiards3d_chinese8")
    assert room_item.available and room_item.room_only
    bridge = ensure_bridge()
    assert bridge.startswith("ws://127.0.0.1:")
    assert ensure_bridge_port() == int(bridge.rsplit(":", 1)[1])
    p1 = SimpleNamespace(mid="u1", nick="P1", seat=0)
    p2 = SimpleNamespace(mid="u2", nick="P2", seat=1)
    fake_session = SimpleNamespace(
        me=p1,
        info=SimpleNamespace(name="room1"),
        roster=lambda: [p1, p2],
        is_host=True,
        game_bridge=bridge,
    )
    net_params = views._room_chinese8_params(fake_session)
    assert "websocketserver=ws%3A%2F%2F127.0.0.1" in net_params
    assert "tableId=room1" in net_params
    assert "userId=u1" in net_params and "opponent.userId=u2" in net_params
    assert "first=1" in net_params
    bridge_http = bridge.replace("ws://", "http://", 1)
    with urllib.request.urlopen(
        f"{bridge_http}/api/online/presence", timeout=5
    ) as resp:
        assert resp.status == 200
    html = (root / "index.html").read_text(encoding="utf-8")
    assert "atr-overrides.css" in html and "atr_i18n.js" in html
    i18n = (root / "atr_i18n.js").read_text(encoding="utf-8")
    assert "等待對手加入" in i18n and "等待对手加入" in i18n
    assert "TRAD_CHARS" in i18n
    css = (root / "atr-overrides.css").read_text(encoding="utf-8")
    assert "#lobbyOverlay" in css and "#atrStandaloneBack" in css
    # 0.5：Windows / Linux 无边框跟随窗口桥
    assert callable(geometry.start) and callable(geometry.snapshot)
    assert callable(standalone._FollowBridge.atr_sync)
    assert "atr_sync" in html and "atrStandaloneBack" in html
    assert "atr_hotseat.js" in html
    url = game_url("ruletype=eightball")
    assert url.startswith("http://127.0.0.1:")
    assert url.endswith("/index.html?ruletype=eightball&locale=en")
    with urllib.request.urlopen(url, timeout=5) as resp:
        assert resp.status == 200
        assert b"viewP1" in resp.read()
    print("billiards3d selftest OK", root)


if __name__ == "__main__":
    _run()
