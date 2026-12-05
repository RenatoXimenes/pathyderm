import base64
import hashlib
import json
import secrets
import string
from datetime import datetime, timedelta

import requests
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy.orm import Session

from pathyderm.api.auth.jwt_handler import get_current_active_user
from pathyderm.db.orm import UserSettings, get_db

router = APIRouter(prefix="/auth/oauth", tags=["OAuth"])

CLIENT_ID = "app_EMoamEEZ73f0CkXaXp7hrann"
ISSUER = "https://auth.openai.com"
# Store pkce state -> {"verifier": str, "user_id": int}
oauth_sessions = {}


def generate_random_string(length=43):
    alphabet = string.ascii_letters + string.digits + "-._~"
    return "".join(secrets.choice(alphabet) for _ in range(length))


def generate_pkce():
    verifier = generate_random_string()
    digest = hashlib.sha256(verifier.encode("utf-8")).digest()
    challenge = base64.urlsafe_b64encode(digest).decode("utf-8").rstrip("=")
    return verifier, challenge


def parse_jwt_claims(token: str):
    parts = token.split(".")
    if len(parts) != 3:
        return None
    try:
        # pad if necessary
        payload = parts[1]
        payload += "=" * ((4 - len(payload) % 4) % 4)
        return json.loads(base64.urlsafe_b64decode(payload).decode("utf-8"))
    except Exception:
        return None


def extract_account_id(id_token: str, access_token: str):
    for token in [id_token, access_token]:
        if not token:
            continue
        claims = parse_jwt_claims(token)
        if claims:
            acc_id = claims.get("chatgpt_account_id")
            if not acc_id and "https://api.openai.com/auth" in claims:
                acc_id = claims["https://api.openai.com/auth"].get("chatgpt_account_id")
            if not acc_id and "organizations" in claims and claims["organizations"]:
                acc_id = claims["organizations"][0].get("id")
            if acc_id:
                return acc_id
    return None


class DevicePollRequest(BaseModel):
    device_auth_id: str
    user_code: str


@router.post("/openai/device/init")
async def openai_device_init(current_user=Depends(get_current_active_user)):
    res = requests.post(f"{ISSUER}/api/accounts/deviceauth/usercode", json={"client_id": CLIENT_ID})
    if not res.ok:
        raise HTTPException(status_code=res.status_code, detail="Failed to initialize device auth")

    data = res.json()
    return {
        "device_auth_id": data.get("device_auth_id"),
        "user_code": data.get("user_code"),
        "verification_url": f"{ISSUER}/codex/device",
        "interval": data.get("interval", 5),
    }


@router.post("/openai/device/poll")
async def openai_device_poll(
    req: DevicePollRequest,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_active_user),
):
    try:
        res = requests.post(
            f"{ISSUER}/api/accounts/deviceauth/token",
            json={"device_auth_id": req.device_auth_id, "user_code": req.user_code},
        )

        if res.status_code == 403 or res.status_code == 404:
            return {"status": "pending"}

        if not res.ok:
            raise HTTPException(status_code=res.status_code, detail="Authorization failed")

        data = res.json()

        token_data = {
            "grant_type": "authorization_code",
            "code": data.get("authorization_code"),
            "redirect_uri": f"{ISSUER}/deviceauth/callback",
            "client_id": CLIENT_ID,
            "code_verifier": data.get("code_verifier"),
        }
        token_res = requests.post(
            f"{ISSUER}/oauth/token",
            data=token_data,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )

        token_res.raise_for_status()

        tokens = token_res.json()
        access_token = tokens.get("access_token")
        refresh_token = tokens.get("refresh_token")
        expires_in = tokens.get("expires_in", 3600)
        id_token = tokens.get("id_token")

        account_id = extract_account_id(id_token, access_token)
        expiry_dt = datetime.utcnow() + timedelta(seconds=expires_in)

        settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
        if not settings:
            settings = UserSettings(user_id=current_user.id)
            db.add(settings)

        settings.openai_access_token = access_token
        settings.openai_refresh_token = refresh_token
        settings.openai_token_expiry = expiry_dt
        if account_id:
            settings.openai_account_id = account_id

        db.commit()

        return {"status": "success"}

    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e)) from e


"""
To handle automatically refreshing the tokens when invoking the LLM, we expose a helper function.
"""


def refresh_openai_token(refresh_token: str) -> dict:
    data = {
        "grant_type": "refresh_token",
        "refresh_token": refresh_token,
        "client_id": CLIENT_ID,
    }
    res = requests.post(
        f"{ISSUER}/oauth/token",
        data=data,
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    res.raise_for_status()
    return res.json()


@router.post("/openai/disconnect")
async def openai_disconnect(
    db: Session = Depends(get_db), current_user=Depends(get_current_active_user)
):
    settings = db.query(UserSettings).filter(UserSettings.user_id == current_user.id).first()
    if settings:
        settings.openai_access_token = None
        settings.openai_refresh_token = None
        settings.openai_token_expiry = None
        settings.openai_account_id = None
        db.commit()
    return {"status": "success", "message": "Successfully disconnected from OpenAI OAuth"}
