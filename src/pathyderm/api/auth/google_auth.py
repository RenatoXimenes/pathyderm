import hashlib
import logging
import os
import time
from datetime import timedelta

import jwt
import requests
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from google_auth_oauthlib.flow import Flow
from sqlalchemy.orm import Session

from pathyderm.api.auth.jwt_handler import (
    ACCESS_TOKEN_EXPIRE_MINUTES,
    ALGORITHM,
    SECRET_KEY,
    create_access_token,
    get_current_user,
    get_password_hash,
)
from pathyderm.db.orm import User, UserSettings, get_db

logger = logging.getLogger("PathRAG_Agent")


def google_auth_enabled() -> bool:
    return os.getenv("ENABLE_GOOGLE_AUTH", "false").lower() in ("1", "true", "yes")


def _require_google_auth_enabled():
    """Google OAuth is opt-in: routes return 404 unless ENABLE_GOOGLE_AUTH=true."""
    if not google_auth_enabled():
        raise HTTPException(
            status_code=404,
            detail="Google OAuth is disabled. Set ENABLE_GOOGLE_AUTH=true to enable it.",
        )


router = APIRouter(
    prefix="/auth/google",
    tags=["Google OAuth"],
    dependencies=[Depends(_require_google_auth_enabled)],
)

# Guard against re-exchange of the same authorization code (cause #1 of invalid_grant).
# Code hash guard already consumed for 15 min (Google expires in ~10 min anyway).
_CONSUMED_CODES: dict[str, float] = {}
_CODE_TTL_SECONDS = 900


def _was_code_consumed(code: str) -> bool:
    now = time.time()
    # Lazy cleanup
    expired = [k for k, t in _CONSUMED_CODES.items() if now - t > _CODE_TTL_SECONDS]
    for k in expired:
        _CONSUMED_CODES.pop(k, None)
    h = hashlib.sha256(code.encode()).hexdigest()[:16]
    if h in _CONSUMED_CODES:
        return True
    _CONSUMED_CODES[h] = now
    return False


SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/drive.readonly",  # read-only: the app only reads/exports files by ID
]


def get_google_client_config():
    client_id = os.getenv("GOOGLE_CLIENT_ID")
    client_secret = os.getenv("GOOGLE_CLIENT_SECRET")
    if not client_id or not client_secret:
        raise HTTPException(
            status_code=500,
            detail="Google Client ID or Secret not configured on server. See google_console_guide.md.",
        )

    return {
        "web": {
            "client_id": client_id,
            "project_id": "pathrag",
            "auth_uri": "https://accounts.google.com/o/oauth2/auth",
            "token_uri": "https://oauth2.googleapis.com/token",
            "auth_provider_x509_cert_url": "https://www.googleapis.com/oauth2/v1/certs",
            "client_secret": client_secret,
            "redirect_uris": [
                os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8000/auth/google/callback")
            ],
        }
    }


@router.get("/login")
async def google_login(request: Request, link_token: str | None = None):
    """
    Initiates the Google OAuth2 login flow.
    """
    client_config = get_google_client_config()
    redirect_uri = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8000/auth/google/callback")

    flow = Flow.from_client_config(client_config, scopes=SCOPES, redirect_uri=redirect_uri)

    authorization_url, _state = flow.authorization_url(
        access_type="offline", include_granted_scopes="true", prompt="consent"
    )

    response = RedirectResponse(authorization_url)
    code_verifier = getattr(flow, "code_verifier", None)
    if code_verifier:
        response.set_cookie(
            key="google_code_verifier", value=code_verifier, httponly=True, max_age=3600
        )
    if link_token:
        response.set_cookie(key="google_link_token", value=link_token, httponly=True, max_age=3600)
    return response


@router.get("/callback")
async def google_callback(
    request: Request,
    state: str | None = None,
    code: str | None = None,
    db: Session = Depends(get_db),
):
    if not code:
        raise HTTPException(status_code=400, detail="Authorization code missing")

    # Guard #1: rejects re-exchange from the same code (F5, React StrictMode, etc.)
    if _was_code_consumed(code):
        logger.warning(
            f"[GoogleOAuth] Authorization code already consumed (hash={hashlib.sha256(code.encode()).hexdigest()[:16]}). "
            f"Likely F5/double-submit on the callback."
        )
        raise HTTPException(
            status_code=400,
            detail=(
                "This authorization code has already been used. Google OAuth codes are single-use. "
                "Close this tab and log in again from the start at /auth/google/login."
            ),
        )

    # Guard #2: OAUTHLIB_RELAX_TOKEN_SCOPE accepts additional scopes returned by Google
    # (e.g. Google can return drive.readonly even by asking for drive only).
    os.environ["OAUTHLIB_RELAX_TOKEN_SCOPE"] = "1"

    client_config = get_google_client_config()
    redirect_uri = os.getenv("GOOGLE_REDIRECT_URI", "http://localhost:8000/auth/google/callback")

    flow = Flow.from_client_config(
        client_config, scopes=SCOPES, state=state, redirect_uri=redirect_uri
    )

    cv = request.cookies.get("google_code_verifier")
    logger.info(
        f"[GoogleOAuth] callback started: state={(state or '')[:8]}..., "
        f"code_len={len(code)}, code_verifier_cookie={'present' if cv else 'MISSING'}, "
        f"redirect_uri={redirect_uri}"
    )

    try:
        kwargs = {}
        if cv:
            kwargs["code_verifier"] = cv
        flow.fetch_token(code=code, **kwargs)
    except Exception as e:
        err_str = str(e)
        # Detailed diagnosis for invalid_grant
        hint = ""
        if "invalid_grant" in err_str.lower():
            if not cv:
                hint = (
                    " The callback did not receive the `google_code_verifier` cookie. "
                    "Check that /auth/google/login and /auth/google/callback use the same domain "
                    "and that the browser allows the necessary cookies."
                )
            else:
                hint = (
                    " Check whether the authorization code expired after 10 minutes, "
                    "the redirect URI differs from the one registered in Google Cloud Console, "
                    "or the server clock differs from Google's by more than five minutes."
                )
        logger.error(f"[GoogleOAuth] Token exchange failed: {err_str}.{hint}")
        raise HTTPException(
            status_code=400, detail=f"Failed to fetch token: {err_str}.{hint}"
        ) from e

    credentials = flow.credentials

    user_info_response = requests.get(
        "https://www.googleapis.com/oauth2/v2/userinfo",
        headers={"Authorization": f"Bearer {credentials.token}"},
    )

    if user_info_response.status_code != 200:
        raise HTTPException(status_code=400, detail="Failed to fetch user info from Google")

    user_info = user_info_response.json()
    email = user_info.get("email")
    if not email:
        raise HTTPException(status_code=400, detail="Email not provided by Google")

    allowed_emails_str = os.getenv("ALLOWED_GOOGLE_EMAILS", "")
    if allowed_emails_str:
        allowed_emails = [e.strip().lower() for e in allowed_emails_str.split(",") if e.strip()]
        if allowed_emails and email.lower() not in allowed_emails:
            raise HTTPException(
                status_code=403, detail="Your email is not authorized to access this system."
            )

    link_token = request.cookies.get("google_link_token")
    link_user = None
    if link_token:
        try:
            payload = jwt.decode(link_token, SECRET_KEY, algorithms=[ALGORITHM])
            username = payload.get("sub")
            if username:
                link_user = db.query(User).filter(User.username == username).first()
        except Exception:
            pass

    if link_user:
        user = link_user
    else:
        user = db.query(User).filter(User.email == email).first()
        if not user:
            user = User(
                username=email,
                email=email,
                hashed_password=get_password_hash("google_oauth_" + os.urandom(8).hex()),
            )
            db.add(user)
            db.commit()
            db.refresh(user)

    settings = db.query(UserSettings).filter(UserSettings.user_id == user.id).first()
    if not settings:
        settings = UserSettings(user_id=user.id)
        db.add(settings)

    settings.google_access_token = credentials.token
    if credentials.refresh_token:
        settings.google_refresh_token = credentials.refresh_token
    if hasattr(credentials, "expiry") and credentials.expiry:
        settings.google_token_expiry = credentials.expiry

    db.commit()

    frontend_url = os.getenv("FRONTEND_URL", "http://localhost:3000")

    if link_user:
        response = RedirectResponse(f"{frontend_url}/settings")
    else:
        access_token_expires = timedelta(minutes=ACCESS_TOKEN_EXPIRE_MINUTES)
        pathrag_token = create_access_token(
            data={"sub": user.username}, expires_delta=access_token_expires
        )
        response = RedirectResponse(f"{frontend_url}/google-callback?token={pathrag_token}")

    response.delete_cookie("google_code_verifier")
    response.delete_cookie("google_link_token")
    return response


@router.post("/logout")
async def google_logout(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    if settings:
        settings.google_access_token = None
        settings.google_refresh_token = None
        settings.google_token_expiry = None
        db.commit()
    return {"status": "success", "message": "Successfully disconnected from Google Drive"}
