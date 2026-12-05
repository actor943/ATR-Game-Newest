# -*- coding: utf-8 -*-
"""为 3D 台球静态站点提供本地 HTTP 服务。

开源项目 billiards 是纯前端站点（three.js + WebGL），由独立原生窗口
（pywebview）加载。为了让 three.js 的 fetch / glTF 资源稳定加载，这里用
标准库起一个仅监听 127.0.0.1 的静态服务器，把 ``assets/billiards3d``
作为站点根目录（完全本地，不经过外网、不调用系统浏览器）。

服务器是进程级单例，首次调用 :func:`ensure_server` 时启动，daemon 线程，
应用退出时自动结束，不会占用固定端口。
"""

from __future__ import annotations

import asyncio
import functools
import http.server
import json
import socket
import sys
import threading
import time
import uuid
from pathlib import Path

from fastapi import Request, Response, WebSocket

_SITE_DIR_NAME = "billiards3d"

_server: http.server.ThreadingHTTPServer | None = None
_server_url: str | None = None
_lock = threading.Lock()


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    """静默版静态文件处理器（避免每次资源请求都刷控制台）。"""

    def log_message(self, fmt: str, *args) -> None:  # noqa: A002
        return


def site_root() -> Path:
    """定位打包在 assets 里的台球站点目录。

    开发态从源码目录向上找；打包态从可执行文件或当前工作目录向上找
    （macOS .app 的资源通常在 ``Contents/Resources/assets``）。
    """
    candidates: list[Path] = []
    for base in (Path(__file__).resolve(), Path(sys.executable).resolve()):
        for parent in [base.parent, *base.parents][:8]:
            path = parent / "assets" / _SITE_DIR_NAME
            if path not in candidates:
                candidates.append(path)
    cwd_candidate = Path.cwd() / "assets" / _SITE_DIR_NAME
    if cwd_candidate not in candidates:
        candidates.append(cwd_candidate)
    for path in candidates:
        if (path / "index.html").is_file():
            return path
    raise FileNotFoundError(
        "找不到 3D 台球资源目录 assets/billiards3d（已尝试："
        + ", ".join(str(p) for p in candidates)
        + "）"
    )


def _new_server(root: Path) -> http.server.ThreadingHTTPServer:
    handler = functools.partial(_QuietHandler, directory=str(root))
    last_error: OSError | None = None
    for _ in range(10):
        try:
            return http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
        except OSError as exc:  # 端口 0 一般总能成功，重试只是兜底
            last_error = exc
    assert last_error is not None
    raise last_error


def ensure_server() -> str:
    """返回站点首页 URL，例如 ``http://127.0.0.1:54321/index.html``。"""
    global _server, _server_url
    with _lock:
        if _server is None or _server_url is None:
            root = site_root()
            _server = _new_server(root)
            threading.Thread(
                target=_server.serve_forever,
                name="billiards3d-http",
                daemon=True,
            ).start()
            host, port = _server.server_address[:2]
            _server_url = f"http://{host}:{port}/index.html"
        return _server_url


def game_url(params: str = "", page_name: str = "index.html") -> str:
    """打开台球页面（可带 URL 参数，如 ``ruletype=eightball&practice``）。

    强制给上游传 ``locale=en``：上游自带的 zh 字典是繁体，简体中文统一由
    ``atr_i18n.js`` 负责，游戏内中 / EN 切换也不会再冒出繁体。
    """
    base = ensure_server()
    root = base.rsplit("/", 1)[0]
    url = f"{root}/{page_name}"
    if "locale=" not in params:
        params = f"{params}&locale=en" if params else "locale=en"
    return f"{url}?{params}" if params else url


# ---------------------------------------------------------------------
# 3D 台球房间联机桥
#
# 上游 billiards 网页自带完整联机事件流（HIT / PLACEBALL / SCORE / …），
# 但它走 Nchan 风格的 /publish + /subscribe。这里用进程内 FastAPI 起一个
# 仅监听 127.0.0.1 的兼容桥：同一 tableId 的发布广播给所有订阅者。
# 房间层继续用 core/net 的 UDP 管席位和开始信号，桥只负责网页对局数据。
# ---------------------------------------------------------------------
_bridge_server: object | None = None
_bridge_url: str | None = None
_bridge_port: int | None = None
_bridge_lock = threading.Lock()


def _free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


def _build_bridge_app():
    from fastapi import FastAPI

    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
    # 页面由静态服务器另一个端口提供，HTTP 发布需要 CORS；只对 http 作用域
    # 加头，WebSocket 作用域必须原样放行（CORSMiddleware 会拒绝 WS 握手）。
    @app.middleware("http")
    async def _cors(request: Request, call_next):
        headers = {
            "Access-Control-Allow-Origin": "*",
            "Access-Control-Allow-Methods": "*",
            "Access-Control-Allow-Headers": "*",
        }
        if request.method == "OPTIONS":
            return Response(status_code=204, headers=headers)
        response = await call_next(request)
        response.headers.update(headers)
        return response

    subscribers: dict[str, set] = {}
    backlog: dict[str, list[dict]] = {}
    lock = asyncio.Lock()

    def _dumps(payload: dict) -> str:
        return json.dumps(payload, separators=(",", ":"), ensure_ascii=False)

    async def _broadcast(channel: str, payload: dict) -> None:
        message = _dumps(payload)
        async with lock:
            targets = list(subscribers.get(channel, ()))
        dead = []
        for target in targets:
            try:
                await target.send_text(message)
            except Exception:                            # noqa: BLE001
                dead.append(target)
        if dead:
            async with lock:
                subscribers.get(channel, set()).difference_update(dead)

    @app.post("/publish/table/{table_id}")
    async def table_publish(table_id: str, request: Request):
        try:
            payload = await request.json()
        except Exception:                                # noqa: BLE001
            payload = {}
        if not isinstance(payload, dict):
            payload = {"data": payload}
        meta = payload.setdefault("meta", {})
        if not isinstance(meta, dict):
            meta = {}
            payload["meta"] = meta
        meta["ts"] = int(time.time() * 1000)
        meta["msgId"] = f"{time.time_ns()}-{uuid.uuid4().hex[:8]}"
        channel = f"table:{table_id}"
        async with lock:
            history = backlog.setdefault(channel, [])
            history.append(payload)
            if len(history) > 300:
                del history[:-300]
        await _broadcast(channel, payload)
        return {"ok": True}

    async def _subscribe(websocket: WebSocket, channel: str):
        await websocket.accept()
        async with lock:
            initial = list(backlog.get(channel, ()))
            subscribers.setdefault(channel, set()).add(websocket)
        for payload in initial:
            # 只补发入桌握手。重放旧的对局事件会让重进同一房间的玩家
            # 拿到上局的球组 / 比分，而上游 ResumeStore 并不会识别它们。
            if payload.get("type") != "joined":
                continue
            try:
                await websocket.send_text(_dumps(payload))
            except Exception:                            # noqa: BLE001
                break
        try:
            while True:
                await websocket.receive_text()
        except Exception:                                # noqa: BLE001
            pass
        finally:
            async with lock:
                subscribers.get(channel, set()).discard(websocket)

    @app.websocket("/subscribe/table/{table_id}")
    async def table_subscribe(websocket: WebSocket, table_id: str):
        await _subscribe(websocket, f"table:{table_id}")

    @app.post("/publish/presence/lobby")
    async def presence_publish(request: Request):
        try:
            payload = await request.json()
        except Exception:                                # noqa: BLE001
            payload = {}
        await _broadcast("presence:lobby", payload)
        return {"ok": True}

    @app.websocket("/subscribe/presence/lobby")
    async def presence_subscribe(websocket: WebSocket):
        await _subscribe(websocket, "presence:lobby")

    @app.post("/api/presence/heartbeat")
    async def presence_heartbeat() -> dict:
        # 上游 Lobby 会定时打心跳；房间席位由 core/net 管，这里只回 200。
        return {"ok": True}

    @app.get("/api/online/presence")
    async def presence_snapshot() -> dict:
        # Lobby 只需要 join 成功；房间席位由 core/net 管，这里不重复维护在线表。
        return {"ts": int(time.time() * 1000), "users": [], "challenges": []}

    return app


def _default_bridge_host() -> str:
    """给桥挑一个局域网可访问的地址；拿不到时才退回本机回环。"""
    try:
        from core.net.discovery import lan_ip
        host = str(lan_ip() or "")
        if host and not host.startswith("127."):
            return host
    except Exception:                                    # noqa: BLE001
        pass
    try:
        host = socket.gethostbyname(socket.gethostname())
        if host and not host.startswith("127."):
            return host
    except Exception:                                    # noqa: BLE001
        pass
    return "127.0.0.1"


def ensure_bridge(advertise_host: str | None = None) -> str:
    """启动（或复用）房间联机桥，返回**两台设备都能访问**的 ws:// 地址。

    桥监听 ``0.0.0.0``，房主把带本机局域网 IP 的地址随 ``start`` 广播给客人；
    客人必须连房主这一座桥，不能自己再起 ``127.0.0.1`` 的本地桥，否则两边
    永远各等各的，卡在「等待对手加入」。
    """
    global _bridge_server, _bridge_url, _bridge_port
    with _bridge_lock:
        if _bridge_server is None or _bridge_port is None:
            try:
                import uvicorn
            except ImportError as exc:                   # pragma: no cover
                raise RuntimeError(
                    "3D 台球房间联机需要 fastapi / uvicorn 依赖"
                ) from exc

            port = _free_port()
            config = uvicorn.Config(
                _build_bridge_app(),
                host="0.0.0.0",
                port=port,
                log_level="error",
                access_log=False,
                loop="asyncio",
                ws="auto",
            )
            server = uvicorn.Server(config)
            thread = threading.Thread(
                target=server.run, name="billiards3d-net-bridge", daemon=True
            )
            thread.start()
            deadline = time.monotonic() + 5
            while not getattr(server, "started", False) and time.monotonic() < deadline:
                time.sleep(0.02)
            if not getattr(server, "started", False):
                raise RuntimeError("3D 台球联机桥启动超时")
            _bridge_server = server
            _bridge_port = port

        host = advertise_host or _default_bridge_host()
        if host in ("", "0.0.0.0", "::"):
            host = _default_bridge_host()
        _bridge_url = f"ws://{host}:{_bridge_port}"
        return _bridge_url
