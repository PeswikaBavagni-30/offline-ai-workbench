"""Sign-up, sign-in (HttpOnly session cookie), sign-out and user search."""

from fastapi import APIRouter, HTTPException, Request, Response

from backend import auth, config
from backend.deps import CurrentUser, require_accounts, session_token
from backend.schemas import Credentials

router = APIRouter(prefix="/auth", tags=["accounts"])
users_router = APIRouter(tags=["accounts"])


def _auth_error(error: auth.AuthError) -> HTTPException:
    return HTTPException(status_code=error.status, detail=error.message)


def _set_session_cookie(request: Request, response: Response, token: str) -> None:
    samesite = config.COOKIE_SAMESITE if config.COOKIE_SAMESITE in ("lax", "strict", "none") else "lax"
    # SameSite=None is only accepted by browsers together with Secure.
    secure = config.COOKIE_SECURE or request.url.scheme == "https" or samesite == "none"
    response.set_cookie(
        config.COOKIE_NAME,
        token,
        max_age=int(config.SESSION_HOURS * 3600),
        httponly=True,  # JavaScript (and so XSS) can't read the session
        secure=secure,
        samesite=samesite,
        path="/",
    )


@router.get("/config")
def auth_config():
    enabled = config.accounts_enabled()
    return {
        "auth_mode": config.AUTH_MODE,
        "registration_open": enabled and auth.registration_open(),
        "first_user": enabled and auth.user_count() == 0,
    }


@router.post("/register")
def register(data: Credentials, request: Request, response: Response):
    require_accounts()
    try:
        user = auth.create_user(data.username, data.password)
    except auth.AuthError as error:
        raise _auth_error(error) from error
    _set_session_cookie(request, response, auth.create_session(user))
    return {"user": user.public()}


@router.post("/login")
def login(data: Credentials, request: Request, response: Response):
    require_accounts()
    ip = request.client.host if request.client else ""
    try:
        user = auth.authenticate(data.username, data.password, ip)
    except auth.AuthError as error:
        raise _auth_error(error) from error
    _set_session_cookie(request, response, auth.create_session(user))
    return {"user": user.public()}


@router.post("/logout")
def logout(request: Request, response: Response):
    require_accounts()
    token = session_token(request)
    if token:
        auth.delete_session(token)
    response.delete_cookie(config.COOKIE_NAME, path="/")
    return {"message": "Signed out"}


@router.get("/me")
def me(user: CurrentUser):
    require_accounts()
    return {"user": user.public() if user else None}


@users_router.get("/users")
def users(user: CurrentUser, q: str = ""):
    require_accounts()
    return {"users": [name for name in auth.search_users(q) if not user or name != user.username]}
