"""
Enforces sign-in on every API route, in one place, so a new route is protected by default.
"""

from fastapi import FastAPI
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from immich_dog_tagger.config import load_config
from immich_dog_tagger.services.auth import AuthService

SESSION_COOKIE = "dog_tagger_session"

#: Reachable without signing in. /health stays open for container health checks, with details
#: left out (see routes/health.py).
PUBLIC_PATHS = frozenset({"/health", "/auth/status", "/auth/login", "/auth/logout"})

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})


def auth_service_for(app: FastAPI) -> AuthService:
    """
    The app's one AuthService, created on first use rather than at import, because importing the
    API must not read configuration or write to the state directory.
    """
    service = getattr(app.state, "auth_service", None)
    if service is None:
        config = load_config()
        service = AuthService(config.app_password, config.state_dir)
        app.state.auth_service = service
    return service


def is_signed_in(request: Request) -> bool:
    return auth_service_for(request.app).is_valid_session(
        request.cookies.get(SESSION_COOKIE)
    )


class AuthMiddleware:
    def __init__(self, app: ASGIApp):
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request = Request(scope)
        response = self._refusal(request)

        await (response or self.app)(scope, receive, send)

    @staticmethod
    def _refusal(request: Request) -> JSONResponse | None:
        if not auth_service_for(request.app).required:
            return None

        # The session cookie is SameSite=Strict, but browsers count another port or subdomain
        # of the same host as the same site, which is common on a home server.
        if request.method not in SAFE_METHODS and request.headers.get(
            "sec-fetch-site", "same-origin"
        ) not in ("same-origin", "none"):
            return JSONResponse(
                {"detail": "Cross-origin request refused"}, status_code=403
            )

        if request.url.path in PUBLIC_PATHS or is_signed_in(request):
            return None

        return JSONResponse({"detail": "Sign in required"}, status_code=401)
