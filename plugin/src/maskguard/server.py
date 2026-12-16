"""Runs the proxy (fixed port) and the control/review server (random port)."""
from __future__ import annotations

import asyncio
import json
import logging
import os
import secrets
import socket
import time
from pathlib import Path
from urllib.parse import urlparse

import uvicorn

from . import config as config_mod
from .control import make_control_app
from .proxy import State, make_app
from .vault import keychain_key, load_encrypted, save_encrypted

LOOPBACK = {"127.0.0.1", "::1", "localhost"}


def runtime_path() -> Path:
    return config_mod.home() / "runtime.json"


def _write_private(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w") as f:
        json.dump(data, f)
    os.replace(tmp, path)


async def run(cfg: config_mod.Config) -> None:
    if cfg.listen_host not in LOOPBACK:
        raise SystemExit("listen_host must be a loopback address")
    up = urlparse(cfg.upstream)
    if up.hostname in LOOPBACK and (up.port or 80) == cfg.listen_port:
        raise SystemExit("upstream points at the proxy itself")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s maskguard %(levelname)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # its INFO lines include request URLs
    state = State(cfg)
    vpath = Path(cfg.vault_path).expanduser()
    key = None
    if cfg.vault_persist:
        key = keychain_key()
        load_encrypted(state.vault, vpath, key)
    token = secrets.token_urlsafe(32)
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", 0))
    port_ref = [sock.getsockname()[1]]
    state.review_url = f"http://127.0.0.1:{port_ref[0]}/?token={token}"
    proxy = uvicorn.Server(uvicorn.Config(make_app(state), host=cfg.listen_host, port=cfg.listen_port,
                                          log_level="warning", access_log=False, lifespan="off"))
    control = uvicorn.Server(uvicorn.Config(make_control_app(state, token, port_ref), log_level="warning",
                                            access_log=False, lifespan="off"))
    rt = runtime_path()
    _write_private(rt, {"pid": os.getpid(), "proxy_url": f"http://{cfg.listen_host}:{cfg.listen_port}",
                        "control_port": port_ref[0], "token": token, "started": time.time()})
    logging.info("proxy on http://%s:%d -> %s; review UI on 127.0.0.1:%d", cfg.listen_host, cfg.listen_port,
                 cfg.upstream, port_ref[0])
    tasks = [asyncio.create_task(proxy.serve()), asyncio.create_task(control.serve(sockets=[sock]))]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    finally:
        proxy.should_exit = control.should_exit = True
        await asyncio.gather(*tasks, return_exceptions=True)
        for p in list(state.queue.pending.values()):  # fail closed on shutdown
            if p.future and not p.future.done():
                state.queue.reject(p.id)
        if cfg.vault_persist and key:
            save_encrypted(state.vault, vpath, key)
        try:
            if json.loads(rt.read_text()).get("pid") == os.getpid():
                rt.unlink()
        except (OSError, ValueError):
            pass
        await state.client.aclose()


def serve() -> None:
    asyncio.run(run(config_mod.load()))
