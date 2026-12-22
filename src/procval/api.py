"""HTTP interface of the local HMI. Reading is open on localhost; every change needs the token of a role."""

from __future__ import annotations

import hmac
import re
import secrets
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import asynccontextmanager
from importlib import resources
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, ConfigDict, Field

from .commands import CommandRejected, Role
from .live import FAULT_LIMITS, SPEEDS, LiveSession, meta
from .scenarios import load
from .supervisor import Command

SECURITY_HEADERS = {
    "Content-Security-Policy": "default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
    "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'",
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), microphone=(), geolocation=()",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cache-Control": "no-store",
}
LOCAL_HOST = re.compile(r"^(127\.0\.0\.1|localhost|\[::1\]|testserver)(:\d{1,5})?$")
MAX_BODY = 4096


class Body(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class CommandBody(Body):
    command: str = Field(max_length=20)
    value: float | None = None


class FaultBody(Body):
    kind: str = Field(max_length=30)
    target: str = Field(default="", max_length=10)
    magnitude: float = 0.0
    seconds: float = 60.0


class SpeedBody(Body):
    speed: int


class ScenarioBody(Body):
    scenario: str = Field(max_length=10)


def create_app(session: LiveSession, tokens: dict[Role, str] | None = None) -> FastAPI:
    tokens = tokens or {r: secrets.token_urlsafe(24) for r in (Role.OPERATOR, Role.SIMULATION)}

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        session.start()
        yield
        session.close()

    app = FastAPI(title="Process HMI", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.state.tokens = tokens

    @app.middleware("http")
    async def guard(request: Request, call_next: Callable[[Request], Awaitable[Response]]) -> Response:
        response: Response
        # A page from another site must not reach this server through a changed DNS name.
        if not LOCAL_HOST.match(request.headers.get("host", "")):
            response = JSONResponse({"detail": "unknown host"}, 400)
        elif int(request.headers.get("content-length") or 0) > MAX_BODY:
            response = JSONResponse({"detail": "request too large"}, 413)
        else:
            response = await call_next(request)
        response.headers.update(SECURITY_HEADERS)
        return response

    def need(role: Role) -> Callable[[str], None]:
        def check(x_role_token: Annotated[str, Header()] = "") -> None:
            if not hmac.compare_digest(x_role_token.encode(), tokens[role].encode()):
                raise HTTPException(403, f"this needs the {role.value} token")

        return check

    operator, simulation = Depends(need(Role.OPERATOR)), Depends(need(Role.SIMULATION))

    @app.get("/api/meta")
    def get_meta() -> dict[str, Any]:
        faults = {k: {"lo": v[0], "hi": v[1]} for k, v in FAULT_LIMITS.items()}
        scenarios = [{"id": s.id, "title": s.title, "category": s.category} for s in load()]
        return {**meta(), "mode": "live", "speeds": SPEEDS, "faults": faults, "scenarios": scenarios}

    @app.get("/api/view")
    def get_view() -> dict[str, Any]:
        return session.view()

    @app.get("/api/history")
    def get_history() -> list[dict[str, Any]]:
        with session.lock:
            return list(session.history)

    @app.get("/api/health")
    def health() -> dict[str, Any]:
        return {"ok": not session.error, "scans": session.sim.k}

    @app.post("/api/command", dependencies=[operator])
    def post_command(body: CommandBody) -> dict[str, bool]:
        if body.command not in Command.__members__ or body.command == "NONE":
            raise HTTPException(422, "unknown command")
        try:
            session.command(Role.OPERATOR, Command[body.command], body.value)
        except CommandRejected as e:
            raise HTTPException(409, str(e)) from None
        return {"accepted": True}

    @app.post("/api/simulation/fault", dependencies=[simulation])
    def post_fault(body: FaultBody) -> dict[str, bool]:
        try:
            session.inject(body.kind, body.target, body.magnitude, body.seconds)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        return {"accepted": True}

    @app.post("/api/simulation/clear", dependencies=[simulation])
    def post_clear() -> dict[str, bool]:
        session.clear_faults()
        return {"accepted": True}

    @app.post("/api/simulation/speed", dependencies=[simulation])
    def post_speed(body: SpeedBody) -> dict[str, bool]:
        if body.speed not in SPEEDS:
            raise HTTPException(422, f"speed must be one of {SPEEDS}")
        session.speed = body.speed
        return {"accepted": True}

    @app.post("/api/simulation/scenario", dependencies=[simulation])
    def post_scenario(body: ScenarioBody) -> dict[str, bool]:
        try:
            session.restart(body.scenario)
        except ValueError as e:
            raise HTTPException(422, str(e)) from None
        return {"accepted": True}

    app.mount("/", StaticFiles(directory=str(resources.files("procval") / "web"), html=True), name="web")
    return app
