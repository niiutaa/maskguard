"""Control server: review API + web review page.

Runs on its own random 127.0.0.1 port (never on the model-facing port).
Every API call needs the per-session token in the X-Maskguard-Token header;
the page itself needs ?token=.  Requests with a foreign Origin or Host
(cross-site / DNS-rebinding) are rejected.  No CORS headers are ever sent.
"""
from __future__ import annotations

import hmac
import time
from importlib import resources

from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response
from starlette.routing import Route

from . import config as config_mod
from .masker import Blocked
from .proxy import State
from .review import ReviewError


class Guard(BaseHTTPMiddleware):
    def __init__(self, app, token: str, port_ref: list[int]):
        super().__init__(app)
        self.token = token
        self.port_ref = port_ref  # filled in once the random port is bound

    async def dispatch(self, request: Request, call_next):
        port = self.port_ref[0]
        allowed_hosts = {f"127.0.0.1:{port}", f"localhost:{port}"}
        if request.headers.get("host") not in allowed_hosts:
            return JSONResponse({"error": "bad host"}, status_code=403)
        origin = request.headers.get("origin")
        if origin is not None and origin not in {f"http://{h}" for h in allowed_hosts}:
            return JSONResponse({"error": "cross-origin request rejected"}, status_code=403)
        if request.headers.get("sec-fetch-site") not in (None, "same-origin", "none"):
            return JSONResponse({"error": "cross-site request rejected"}, status_code=403)
        supplied = request.headers.get("x-maskguard-token") or (
            request.query_params.get("token") if request.url.path == "/" else None)
        if not supplied or not hmac.compare_digest(supplied, self.token):
            return JSONResponse({"error": "missing or invalid session token"}, status_code=401)
        resp = await call_next(request)
        resp.headers["cache-control"] = "no-store"
        resp.headers["x-frame-options"] = "DENY"
        resp.headers["referrer-policy"] = "no-referrer"
        resp.headers["content-security-policy"] = (
            "default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; "
            "connect-src 'self'; frame-ancestors 'none'")
        return resp


def make_control_app(state: State, token: str, port_ref: list[int]) -> Starlette:
    q = state.queue

    def ok(data=None, **kw):
        return JSONResponse({"ok": True, **({"data": data} if data is not None else {}), **kw})

    def fail(msg: str, status: int = 400):
        return JSONResponse({"ok": False, "error": msg}, status_code=status)

    async def body(request: Request) -> dict:
        try:
            d = await request.json()
            return d if isinstance(d, dict) else {}
        except ValueError:
            return {}

    def pid_of(request: Request):
        v = request.path_params.get("pid")
        return None if v in (None, "next") else int(v)

    async def page(request: Request):
        html = resources.files("maskguard").joinpath("webui.html").read_text()
        return HTMLResponse(html)

    async def status(request: Request):
        if request.headers.get("x-maskguard-ui"):
            state.last_ui_poll = time.time()
        return ok({
            "pending": [{"id": p.id, "route": p.route, "expires_in": p.view(state.masker, reveal=False)["expires_in"]}
                        for p in q.pending.values()],
            "events": q.events,
            "review_mode": state.cfg.review_mode,
            "stats": dict(state.stats),
            "masked_types": dict(state.masked_types),
            "vault": state.vault.summary(),
            "tolerant_placeholder_fixes": state.vault.tolerant_hits,
            "unknown_placeholders": state.vault.unknown_hits,
        })

    async def pending(request: Request):
        try:
            return ok(q.get(pid_of(request)).view(state.masker))
        except ReviewError as e:
            return fail(str(e), 404)

    async def payload(request: Request):
        try:
            p = q.get(pid_of(request))
        except ReviewError as e:
            return fail(str(e), 404)
        return Response(p.masked, media_type="application/json", headers={"x-payload-sha256": p.sha})

    def edit(fn):
        async def handler(request: Request):
            d = await body(request)
            pid = pid_of(request)
            try:
                res = fn(pid, d)
                return ok(q.get(pid if pid is not None else res).view(state.masker) if res is not False else None)
            except ReviewError as e:
                return fail(str(e))
            except Blocked as e:  # an edit made the request block-only: reject it
                try:
                    q.reject(pid)
                except ReviewError:
                    pass
                return fail(str(e))
            except (KeyError, TypeError, ValueError) as e:
                return fail(f"bad request: {type(e).__name__}")
        return handler

    def _toggle(pid, d):
        return q.toggle(pid, int(d["n"])).id

    def _mask(pid, d):
        if "text" in d:
            q.add_text(pid, str(d["text"]), d.get("type", "CUSTOM"))
            return q.get(pid).id
        return q.add_span(pid, int(d["segment"]), int(d["start"]), int(d["end"]), d.get("type", "CUSTOM")).id

    def _approve(pid, d):
        q.approve(pid, str(d["sha256"]))
        return False

    def _reject(pid, d):
        q.reject(pid)
        return False

    async def dictionary(request: Request):
        d = await body(request)
        term = str(d.get("term", "")).strip()
        if not term:
            return fail("empty term")
        action = d.get("action")
        if action == "add_term":
            ty = d.get("type", "CUSTOM")
            config_mod.persist_dictionary(add_term=(term, ty))
            from .placeholder import sanitize_type

            state.cfg.terms[term] = sanitize_type(ty)
            state.cfg.allow.discard(term.lower())
        elif action == "allow":
            config_mod.persist_dictionary(allow=term)
            state.cfg.allow.add(term.lower())
            state.cfg.terms = {k: v for k, v in state.cfg.terms.items() if k.lower() != term.lower()}
        else:
            return fail("action must be add_term or allow")
        state.cfg.bump()
        # re-evaluate held requests under the new dictionary
        for p in list(q.pending.values()):
            try:
                p.recompute(state.masker)
            except Blocked:
                q.reject(p.id)
        q.events += 1
        return ok()

    async def preview(request: Request):
        d = await body(request)
        text = str(d.get("text", ""))
        dry = state.vault.clone()
        masked, spans = state.masker.mask_text(text, dry)
        return ok({"masked": masked, "spans": [
            {"start": s.start, "end": s.end, "type": s.type, "source": s.source, "text": text[s.start:s.end]}
            for s in spans]})

    async def vault(request: Request):
        if request.query_params.get("reveal") == "1":
            return ok({"summary": state.vault.summary(), "entries": state.vault.items()})
        return ok({"summary": state.vault.summary()})

    routes = [
        Route("/", page),
        Route("/api/status", status),
        Route("/api/pending/{pid}", pending),
        Route("/api/pending/{pid}/payload", payload),
        Route("/api/pending/{pid}/toggle", edit(_toggle), methods=["POST"]),
        Route("/api/pending/{pid}/mask", edit(_mask), methods=["POST"]),
        Route("/api/pending/{pid}/approve", edit(_approve), methods=["POST"]),
        Route("/api/pending/{pid}/reject", edit(_reject), methods=["POST"]),
        Route("/api/dictionary", dictionary, methods=["POST"]),
        Route("/api/preview", preview, methods=["POST"]),
        Route("/api/vault", vault),
    ]
    return Starlette(routes=routes, middleware=[Middleware(Guard, token=token, port_ref=port_ref)])
