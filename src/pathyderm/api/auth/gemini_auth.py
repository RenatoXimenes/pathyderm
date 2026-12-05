import asyncio
import base64
import hashlib
import logging
import os
import urllib.parse
from datetime import datetime, timedelta

import jwt
import requests
from aiohttp import web
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from pathyderm.api.auth.jwt_handler import ALGORITHM, SECRET_KEY, get_current_user
from pathyderm.db.orm import SessionLocal, User, UserSettings, get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/auth/gemini", tags=["Gemini CLI OAuth"])

# Gemini OAuth client credentials (set via environment variables)
GEMINI_CLIENT_ID = os.environ.get("GEMINI_CLIENT_ID", "")
GEMINI_CLIENT_SECRET = os.environ.get("GEMINI_CLIENT_SECRET", "")
GEMINI_REDIRECT_URI = "http://localhost:8085/oauth2callback"
GEMINI_SCOPES = [
    "https://www.googleapis.com/auth/cloud-platform",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
]

# Global state to pass tokens back from the 8085 server
_callback_futures = {}


def refresh_gemini_token(refresh_token: str) -> dict:
    token_response = requests.post(
        "https://oauth2.googleapis.com/token",
        data={
            "client_id": GEMINI_CLIENT_ID,
            "client_secret": GEMINI_CLIENT_SECRET,
            "refresh_token": refresh_token,
            "grant_type": "refresh_token",
        },
        headers={"Content-Type": "application/x-www-form-urlencoded"},
        timeout=20,
    )
    token_response.raise_for_status()
    return token_response.json()


def ensure_valid_gemini_oauth_token(
    db: Session,
    settings: UserSettings,
    min_validity_seconds: int = 90,
) -> str | None:
    access_token = getattr(settings, "gemini_oauth_token", None)
    if not access_token:
        return None

    expiry = getattr(settings, "gemini_token_expiry", None)
    now = datetime.utcnow()
    if expiry and expiry > now + timedelta(seconds=min_validity_seconds):
        return access_token

    refresh_token = getattr(settings, "gemini_refresh_token", None)
    if not refresh_token:
        logger.warning("Gemini OAuth token expired and no refresh token is available")
        return access_token

    try:
        refreshed = refresh_gemini_token(refresh_token)
        new_access_token = refreshed.get("access_token")
        if not new_access_token:
            logger.error("Gemini token refresh response did not include access_token")
            return access_token

        settings.gemini_oauth_token = new_access_token
        if refreshed.get("refresh_token"):
            settings.gemini_refresh_token = refreshed.get("refresh_token")
        expires_in = int(refreshed.get("expires_in", 3600))
        settings.gemini_token_expiry = now + timedelta(seconds=expires_in)
        db.commit()
        return new_access_token
    except Exception as e:
        logger.error(f"Failed to refresh Gemini OAuth token: {e}")
        db.rollback()
        return access_token


def generate_pkce():
    verifier = base64.urlsafe_b64encode(os.urandom(32)).rstrip(b"=").decode("utf-8")
    digest = hashlib.sha256(verifier.encode("utf-8")).digest()
    challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("utf-8")
    return verifier, challenge


async def oauth_callback_handler(request):
    code = request.query.get("code")
    state = request.query.get("state")
    if not code or not state:
        return web.Response(text="Authorization failed: missing code or state.", status=400)

    if state in _callback_futures and not _callback_futures[state].done():
        _callback_futures[state].set_result(code)

    frontend_url = os.getenv("FRONTEND_URL", "http://localhost:3000")
    html_content = f"""
    <html>
    <head>
        <title>Auth Success</title>
        <script>
            window.location.href = "{frontend_url}/settings";
        </script>
    </head>
    <body style="font-family: sans-serif; text-align: center; margin-top: 50px;">
        <h2>Authentication Successful!</h2>
        <p>You can close this window. Redirecting back to PathRAG...</p>
    </body>
    </html>
    """
    return web.Response(text=html_content, content_type="text/html")


async def start_callback_server(state: str, timeout: int = 120):
    """Spins up a temporary web server on port 8085 to catch the OAuth redirect"""
    future = asyncio.Future()
    _callback_futures[state] = future

    app = web.Application()
    app.router.add_get("/oauth2callback", oauth_callback_handler)

    runner = web.AppRunner(app)
    await runner.setup()

    # Try to bind to 8085. If it's already in use, we assume another login is happening or external OAuth process bound it.
    try:
        site = web.TCPSite(runner, "localhost", 8085)
        await site.start()
        logger.info("Started temporary OAuth listener on localhost:8085")

        # Wait for the future to resolve or timeout
        code = await asyncio.wait_for(future, timeout=timeout)
        return code
    except TimeoutError:
        logger.error("OAuth callback listener timed out")
        return None
    except Exception as e:
        logger.error(f"Failed to start OAuth server: {e}")
        return None
    finally:
        await runner.cleanup()
        _callback_futures.pop(state, None)


@router.get("/login")
async def gemini_login(request: Request, link_token: str | None = None):
    """
    Initiates the Gemini CLI OAuth2 login flow using a local port 8085 listener.
    """
    user_id = None
    token = link_token

    # 1. First try link_token
    # 2. Then try Authorization header
    if not token:
        auth_header = request.headers.get("Authorization")
        if auth_header and auth_header.startswith("Bearer "):
            token = auth_header.split(" ")[1]

    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated (no token provided)")

    try:
        payload = jwt.decode(token, SECRET_KEY, algorithms=[ALGORITHM])
        username: str = payload.get("sub")
        if not username:
            raise HTTPException(status_code=401, detail="Not authenticated (invalid payload)")

        db = SessionLocal()
        try:
            link_user = db.query(User).filter(User.username == username).first()
            if not link_user:
                raise HTTPException(status_code=401, detail="Not authenticated (user not found)")
            user_id = link_user.id
        finally:
            db.close()
    except Exception as e:
        logger.error(f"JWT decode error: {e}")
        raise HTTPException(status_code=401, detail="Not authenticated (invalid token)") from e
    verifier, challenge = generate_pkce()
    state = base64.urlsafe_b64encode(os.urandom(16)).rstrip(b"=").decode("utf-8")

    auth_url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode(
        {
            "client_id": GEMINI_CLIENT_ID,
            "redirect_uri": GEMINI_REDIRECT_URI,
            "response_type": "code",
            "scope": " ".join(GEMINI_SCOPES),
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "access_type": "offline",
            "prompt": "consent",
            "state": state,
        }
    )

    # Start the callback listener directly within the login request in the background
    # Wait, if we do it here, we block the redirect! We must do it as an async task
    asyncio.create_task(run_auth_flow(user_id, state, verifier))  # noqa: RUF006 - fire-and-forget background task

    return RedirectResponse(auth_url)


async def run_auth_flow(user_id: int, state: str, verifier: str):
    code = await start_callback_server(state)
    if not code:
        return

    try:
        # Exchange code for token
        token_response = requests.post(
            "https://oauth2.googleapis.com/token",
            data={
                "client_id": GEMINI_CLIENT_ID,
                "client_secret": GEMINI_CLIENT_SECRET,
                "code": code,
                "code_verifier": verifier,
                "redirect_uri": GEMINI_REDIRECT_URI,
                "grant_type": "authorization_code",
            },
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

        if token_response.status_code != 200:
            logger.error(f"Failed to exchange Gemini token: {token_response.text}")
            return

        data = token_response.json()

        # Open DB session manually because this is a background task
        from pathyderm.db.orm import SessionLocal

        db = SessionLocal()
        try:
            settings = db.query(UserSettings).filter(UserSettings.user_id == user_id).first()
            if not settings:
                settings = UserSettings(user_id=user_id)
                db.add(settings)

            settings.gemini_oauth_token = data.get("access_token")
            if "refresh_token" in data:
                settings.gemini_refresh_token = data.get("refresh_token")

            if "expires_in" in data:
                settings.gemini_token_expiry = datetime.utcnow() + timedelta(
                    seconds=data.get("expires_in")
                )

            db.commit()
            logger.info("Successfully updated Gemini OAuth credentials in database")
        finally:
            db.close()
    except Exception as e:
        logger.error(f"Error during Gemini auth background task: {e}")


@router.post("/logout")
async def gemini_logout(
    db: Session = Depends(get_db), current_user: User = Depends(get_current_user)
):
    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    if settings:
        # Avoid revoking standard google token, just clear the gemini cli ones
        settings.gemini_oauth_token = None
        settings.gemini_refresh_token = None
        settings.gemini_token_expiry = None
        db.commit()
    return {
        "status": "success",
        "message": "Successfully disconnected from Gemini CLI OAuth",
    }
