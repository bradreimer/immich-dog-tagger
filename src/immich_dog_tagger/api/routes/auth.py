from fastapi import APIRouter, HTTPException, Request, Response

from immich_dog_tagger.api.auth import (
    SESSION_COOKIE,
    auth_service_for,
    is_signed_in,
)
from immich_dog_tagger.api.schemas import AuthStatusResponse, SignInRequest
from immich_dog_tagger.services.auth import (
    SESSION_LIFETIME_SECONDS,
    TooManyAttemptsError,
)

router = APIRouter(prefix="/auth")


@router.get("/status", response_model=AuthStatusResponse)
def status(request: Request):
    return AuthStatusResponse(
        required=auth_service_for(request.app).required,
        signed_in=is_signed_in(request),
    )


@router.post("/login", response_model=AuthStatusResponse)
def login(credentials: SignInRequest, request: Request, response: Response):
    service = auth_service_for(request.app)

    if not service.required:
        return AuthStatusResponse(required=False, signed_in=True)

    try:
        token = service.sign_in(credentials.password)
    except TooManyAttemptsError as e:
        raise HTTPException(
            status_code=429,
            detail="Too many attempts. Wait a minute, and then try again.",
            headers={"Retry-After": str(e.retry_after_seconds)},
        ) from e

    if token is None:
        raise HTTPException(status_code=401, detail="That password isn't right.")

    response.set_cookie(
        SESSION_COOKIE,
        token,
        max_age=SESSION_LIFETIME_SECONDS,
        httponly=True,
        samesite="strict",
        secure=_is_https(request),
    )
    return AuthStatusResponse(required=True, signed_in=True)


@router.post("/logout", status_code=204)
def logout(response: Response):
    response.delete_cookie(SESSION_COOKIE, httponly=True, samesite="strict")


def _is_https(request: Request) -> bool:
    # Only decides whether the browser may send the cookie over plain HTTP, so trusting a
    # forwarded header here can't be used to get in.
    forwarded = request.headers.get("x-forwarded-proto", request.url.scheme)
    return forwarded.split(",")[0].strip() == "https"
