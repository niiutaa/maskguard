"""Model-facing proxy (the port ANTHROPIC_BASE_URL points at).

Routes:
  POST /v1/messages               mask -> (review) -> forward -> unmask (JSON or SSE)
  POST /v1/messages/count_tokens  mask -> forward (no review, nothing to unmask)
  POST /v1/chat/completions       OpenAI-compatible: same as /v1/messages
  GET  /_maskguard/health         liveness for hooks (no data)
  GET  anything else              passed through
  POST anything else              forwarded only if no detector fires, else blocked

Anything unexpected while masking blocks the request (fail closed).
"""
from __future__ import annotations

import asyncio
import json
import logging
import subprocess
import sys
import time
from collections import Counter
from dataclasses import dataclass, field

import httpx
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse
from starlette.routing import Route

from .config import Config
from .masker import Blocked, Masker
from .review import Pending, ReviewQueue
from .stream import (AnthropicStreamTransformer, OpenAIStreamTransformer, transform_stream,
                     unmask_anthropic_message, unmask_openai_response)
from .vault import Vault

log = logging.getLogger("maskguard")

HOP_BY_HOP = {"host", "content-length", "connection", "keep-alive", "transfer-encoding", "te", "trailer",
              "upgrade", "proxy-authorization", "proxy-connection", "accept-encoding"}
RESP_DROP = {"content-length", "content-encoding", "transfer-encoding", "connection", "keep-alive"}


@dataclass
class State:
    cfg: Config
    vault: Vault = field(default_factory=Vault)
    client: httpx.AsyncClient | None = None
    masker: Masker = None  # type: ignore[assignment]
    queue: ReviewQueue = None  # type: ignore[assignment]
    stats: Counter = field(default_factory=Counter)
    masked_types: Counter = field(default_factory=Counter)
    review_url: str | None = None  # set by the server once the control port is known
    last_ui_poll: float = 0.0

    def maybe_open_review_page(self) -> None:
        if (self.cfg.open_browser and self.review_url and sys.platform == "darwin"
                and time.time() - self.last_ui_poll > 3):
            subprocess.Popen(["open", self.review_url], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.last_ui_poll = time.time()

    def __post_init__(self) -> None:
        self.masker = Masker(self.cfg, self.vault)
        self.queue = ReviewQueue(self.masker)
        if self.client is None:
            self.client = httpx.AsyncClient(timeout=httpx.Timeout(connect=15, read=900, write=120, pool=15))


def error(status: int, message: str, etype: str = "permission_error") -> JSONResponse:
    # Anthropic error shape; 403 is not retried by Claude Code, so a block
    # doesn't loop into repeated review prompts.
    return JSONResponse({"type": "error", "error": {"type": etype, "message": f"maskguard: {message}"}},
                        status_code=status)


def _fwd_headers(request: Request) -> dict[str, str]:
    h = {k: v for k, v in request.headers.items() if k.lower() not in HOP_BY_HOP}
    h["accept-encoding"] = "identity"
    return h


def _resp_headers(resp: httpx.Response) -> dict[str, str]:
    return {k: v for k, v in resp.headers.items() if k.lower() not in RESP_DROP}


def make_app(state: State) -> Starlette:
    cfg = state.cfg

    async def masked_route(request: Request, flavor: str, review: bool, unmask: bool) -> Response:
        body = await request.body()
        try:
            payload = json.loads(body)
            if not isinstance(payload, dict):
                raise ValueError
        except ValueError:
            return error(400, "request body is not a JSON object", "invalid_request_error")
        m = state.masker
        collect = m.collect_openai if flavor == "openai" else m.collect_anthropic

        def prepare():
            # CPU-bound (regexes, optional spaCy): runs in a worker thread so
            # other in-flight streams keep flowing.  Masker.lock serialises it.
            work, segs, typed, stripped = collect(payload)
            m.detect(segs)
            m.check_strictness(segs)
            cands = m.review_candidates(segs, typed, cfg.review_mode) if review else []
            return work, segs, cands, stripped, (None if cands else m.build(work, segs))

        try:
            work, segs, cands, stripped, masked = await asyncio.to_thread(prepare)
            if stripped:
                state.stats["attachments_stripped"] += len(stripped)
            if cands:
                p = Pending(work, segs, [s.id for s in cands], request.url.path, cfg.review_timeout)
                state.stats["held"] += 1
                state.maybe_open_review_page()
                masked = await state.queue.submit(p, request.is_disconnected)
        except Blocked as e:
            state.stats["blocked"] += 1
            log.warning("blocked: %s", e)
            return error(403, str(e))
        except Exception as e:  # noqa: BLE001 - fail closed on anything unexpected
            state.stats["errors"] += 1
            log.error("masking failed (%s); request blocked", type(e).__name__)
            return error(403, f"masking failed ({type(e).__name__}); request blocked (fail closed)")
        if review:
            m.mark_seen(segs)
        for s in segs:
            for sp in s.spans:
                state.masked_types[sp.type] += 1
        state.stats["forwarded"] += 1
        base = cfg.openai_upstream if flavor == "openai" else cfg.upstream
        return await forward(request, base, masked, flavor if unmask else None)

    async def forward(request: Request, base: str, content: bytes | None, flavor: str | None) -> Response:
        url = base.rstrip("/") + request.url.path + (f"?{request.url.query}" if request.url.query else "")
        req = state.client.build_request(request.method, url, headers=_fwd_headers(request), content=content)
        try:
            resp = await state.client.send(req, stream=True)
        except httpx.HTTPError as e:
            return error(502, f"upstream unreachable ({type(e).__name__})", "api_error")
        ctype = resp.headers.get("content-type", "")
        if flavor and "text/event-stream" in ctype:
            tr = AnthropicStreamTransformer(state.vault) if flavor == "anthropic" else OpenAIStreamTransformer(state.vault)

            async def gen():
                try:
                    async for out in transform_stream(resp.aiter_raw(), tr):
                        yield out
                finally:
                    await resp.aclose()

            return StreamingResponse(gen(), status_code=resp.status_code, headers=_resp_headers(resp),
                                     media_type="text/event-stream")
        data = await resp.aread()
        await resp.aclose()
        if flavor and "json" in ctype:
            try:
                obj = json.loads(data)
                if flavor == "anthropic":
                    obj = unmask_anthropic_message(obj, state.vault) if obj.get("type") == "message" \
                        else state.vault.unmask_obj(obj)
                else:
                    obj = unmask_openai_response(obj, state.vault)
                data = json.dumps(obj, ensure_ascii=False).encode()
            except ValueError:
                pass
        return Response(data, status_code=resp.status_code, headers=_resp_headers(resp))

    async def messages(request: Request) -> Response:
        return await masked_route(request, "anthropic", review=True, unmask=True)

    async def count_tokens(request: Request) -> Response:
        return await masked_route(request, "anthropic", review=False, unmask=False)

    async def chat_completions(request: Request) -> Response:
        return await masked_route(request, "openai", review=True, unmask=True)

    async def health(request: Request) -> Response:
        return JSONResponse({"ok": True, "service": "maskguard", "held": len(state.queue.pending)})

    async def other(request: Request) -> Response:
        if request.method in ("GET", "HEAD", "OPTIONS"):
            return await forward(request, cfg.upstream, None, None)
        body = await request.body()
        try:
            payload = json.loads(body) if body else {}
            segs: list = []
            state.masker._walk_generic(payload, (), segs, "other", False)
            state.masker.detect(segs)
            if any(sp.source != "literal" for s in segs for sp in s.spans):
                raise Blocked(f"sensitive data in a request to unsupported route {request.url.path}")
        except Blocked as e:
            state.stats["blocked"] += 1
            return error(403, str(e))
        except Exception:  # noqa: BLE001
            state.stats["blocked"] += 1
            return error(403, f"cannot inspect request to {request.url.path}; blocked (fail closed)")
        return await forward(request, cfg.upstream, body, None)

    routes = [
        Route("/v1/messages", messages, methods=["POST"]),
        Route("/v1/messages/count_tokens", count_tokens, methods=["POST"]),
        Route("/v1/chat/completions", chat_completions, methods=["POST"]),
        Route("/_maskguard/health", health, methods=["GET"]),
        Route("/{path:path}", other, methods=["GET", "HEAD", "OPTIONS", "POST", "PUT", "PATCH", "DELETE"]),
    ]
    return Starlette(routes=routes)
