"""Exercise registration, authentication, and folder routes on PostgreSQL."""

from urllib.parse import urlparse
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import delete

from pathyderm.db.orm import Folder, User
from pathyderm.db.session import get_session


def test_account_and_folder_workflow(monkeypatch):
    monkeypatch.setenv("ENABLE_GOOGLE_AUTH", "false")

    from pathyderm.main import app

    username = f"e2e_{uuid4().hex}"
    password = uuid4().hex

    try:
        with TestClient(app) as client:
            assert client.get("/auth/google/login").status_code == 404
            with monkeypatch.context() as oauth_env:
                oauth_env.setenv("ENABLE_GOOGLE_AUTH", "true")
                oauth_env.setenv("GOOGLE_CLIENT_ID", "fixture-client-id")
                oauth_env.setenv("GOOGLE_CLIENT_SECRET", "fixture-client-secret")
                redirect = client.get("/auth/google/login", follow_redirects=False)
                assert redirect.status_code == 307
                assert urlparse(redirect.headers["location"]).netloc == "accounts.google.com"

            register = client.post(
                "/register",
                json={
                    "username": username,
                    "email": f"{username}@example.com",
                    "password": password,
                },
            )
            assert register.status_code == 200, register.text
            login = client.post("/token", data={"username": username, "password": password})
            assert login.status_code == 200, login.text
            headers = {"Authorization": f"Bearer {login.json()['access_token']}"}

            create = client.post("/folders/", json={"name": "Sample folder"}, headers=headers)
            assert create.status_code == 200, create.text
            folder_id = create.json()["id"]
            folders = client.get("/folders/", headers=headers)
            assert folders.status_code == 200, folders.text
            assert [folder["id"] for folder in folders.json()["folders"]] == [folder_id]
    finally:
        with get_session() as session:
            user_ids = session.query(User.id).filter(User.username == username).scalar_subquery()
            session.execute(delete(Folder).where(Folder.user_id == user_ids))
            session.execute(delete(User).where(User.username == username))
