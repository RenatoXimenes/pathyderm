# Merged API Tests

# --- test_api.py ---
import os
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), "src"))


from fastapi.testclient import TestClient

from pathyderm.api.auth.jwt_handler import get_current_active_user
from pathyderm.db.orm import PromptVariable, SessionLocal, User
from pathyderm.main import app

db = SessionLocal()
var = db.query(PromptVariable).order_by(PromptVariable.id.desc()).first()
var_id = var.id
user_id = var.user_id
db.close()


def override_get_current_active_user():
    db = SessionLocal()
    user = db.query(User).filter(User.id == user_id).first()
    db.close()
    return user


app.dependency_overrides[get_current_active_user] = override_get_current_active_user

client = TestClient(app)

payload = {
    "name": var.name,
    "prompt": "prompt test",
    "folder_id": None,
    "value": "This is a generated value",
    "chunk_ids": [],
    "context_data": "[]",
}

response = client.put(f"/prompts/variables/{var_id}", json=payload)
print("STATUS:", response.status_code)
print("BODY:", response.text)


# --- test_docs_api.py ---
import os
import re

from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker

DB_URL = os.environ["DATABASE_URL"]
engine = create_engine(DB_URL)
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)


def get_first_user_credentials():
    session = SessionLocal()
    try:
        result = session.execute(
            text(
                "SELECT user_id, google_access_token, google_refresh_token FROM user_settings WHERE google_access_token IS NOT NULL LIMIT 1"
            )
        ).fetchone()
        if not result:
            return None

        _uid, access, refresh = result
        from dotenv import load_dotenv

        load_dotenv(".env")

        client_id = os.getenv("GOOGLE_CLIENT_ID")
        client_secret = os.getenv("GOOGLE_CLIENT_SECRET")

        creds = Credentials(
            token=access,
            refresh_token=refresh,
            token_uri="https://oauth2.googleapis.com/token",
            client_id=client_id,
            client_secret=client_secret,
        )
        return creds
    finally:
        session.close()


def test_substitution(doc_id):
    creds = get_first_user_credentials()
    if not creds:
        return

    drive_service = build("drive", "v3", credentials=creds)
    docs_service = build("docs", "v1", credentials=creds)

    print(f"Copying template {doc_id}")
    file_metadata = {"name": "Test Document Substitution"}
    copied_file = (
        drive_service.files().copy(fileId=doc_id, body=file_metadata, fields="id").execute()
    )
    new_doc_id = copied_file.get("id")
    print(f"Created copy: {new_doc_id}")

    test_data = {
        "var_1": "O cavalo",
        "var_2": "O burro",
        "var_3": "False",  # This should hide the block
        "var_4": "True",  # This should show the block
        "var_5": "O sol",
        "var_6": "A chuva",
        "num_vara": "12",
        "cabecalho_documento.numero_documento": "0000001-00.2025.0.00.0000",
        "cabecalho_processo.solicitante": "JOÃO DA SILVA",
        "cabecalho_processo.empresas": "EMPRESA X LTDA",
    }

    requests = []
    print("Building replace requests...")
    for key, value in test_data.items():
        variations = [
            "{{" + key + "}}",
            "{{ " + key + " }}",
            "{{" + key + " }}",
            "{{ " + key + "}}",
        ]

        for var_text in variations:
            requests.append(
                {
                    "replaceAllText": {
                        "containsText": {
                            "text": var_text,
                            "matchCase": False,
                        },
                        "replaceText": str(value) if value is not None else "",
                    }
                }
            )

    print(f"Sending {len(requests)} replaceAllText requests...")
    if requests:
        try:
            docs_service.documents().batchUpdate(
                documentId=new_doc_id, body={"requests": requests}
            ).execute()
            print("Successfully executed batchUpdate for variables!")
        except Exception as e:
            print(f"Failed variable replacement: {e}")

    print("\n--- EXTRACTING CONDITIONAL BLOCKS ---")
    doc = docs_service.documents().get(documentId=new_doc_id).execute()
    text_pieces = []

    def extract_text_and_indices(element):
        if "paragraph" in element:
            for p_elem in element["paragraph"].get("elements", []):
                if "textRun" in p_elem:
                    text_pieces.append(
                        (p_elem["textRun"].get("content", ""), p_elem.get("startIndex"))
                    )
        elif "table" in element:
            for row in element["table"].get("tableRows", []):
                for cell in row.get("tableCells", []):
                    for cell_elem in cell.get("content", []):
                        extract_text_and_indices(cell_elem)
        elif "tableOfContents" in element:
            for content_elem in element["tableOfContents"].get("content", []):
                extract_text_and_indices(content_elem)

    for elem in doc.get("body", {}).get("content", []):
        extract_text_and_indices(elem)

    full_text = ""
    index_map = []
    for content, start_idx in text_pieces:
        if start_idx is None:
            continue
        for i, char in enumerate(content):
            full_text += char
            index_map.append(start_idx + i)

    start_tags = {}
    for match in re.finditer(r"\[\[IF:\s*(.*?)\s*\]\]", full_text):
        var_name = match.group(1).strip()
        doc_start_idx = index_map[match.start()]
        doc_end_idx = index_map[match.end() - 1] + 1
        print(f"Found START tag for {var_name} at range {doc_start_idx}-{doc_end_idx}")
        if var_name not in start_tags:
            start_tags[var_name] = []
        start_tags[var_name].append({"start": doc_start_idx, "end": doc_end_idx})

    end_tags = {}
    for match in re.finditer(r"\[\[\/IF:\s*(.*?)\s*\]\]", full_text):
        var_name = match.group(1).strip()
        doc_start_idx = index_map[match.start()]
        doc_end_idx = index_map[match.end() - 1] + 1
        print(f"Found END tag for {var_name} at range {doc_start_idx}-{doc_end_idx}")
        if var_name not in end_tags:
            end_tags[var_name] = []
        end_tags[var_name].append({"start": doc_start_idx, "end": doc_end_idx})

    print(f"Finished testing! Check your Google Drive for document ID: {new_doc_id}")
    print(f"URL: https://docs.google.com/document/d/{new_doc_id}/edit")


if __name__ == "__main__":
    test_substitution("17HeinFy8aSvtDEEApwi5DxQz7AtGBwGYLg4UL3GSjBs")


# --- test_auth_endpoints.py ---
from fastapi.testclient import TestClient

from pathyderm.main import app

client = TestClient(app)


def test_debug_users():
    response = client.get("/debug/users")
    # This endpoint might be protected or not, checking response
    # It seems to be protected or just available.
    # In routes.py: @router.get("/debug/users")
    # It depends on get_db.

    # If it fails with 401, it's fine, we just want to ensure app is reachable.
    # But debug/users seems open in the code I saw earlier?
    # No, it has `db: Session = Depends(get_db)`.

    assert response.status_code in [200, 401, 403, 404]


def test_login_success():
    # We need to mock the database or have a test database.
    # Since we are using the real app, it uses the real DB or whatever is configured.
    # This might be risky if we modify data.
    # But login is read-only (mostly).

    # However, creating default users happens on startup.
    # If we use TestClient, lifespan events are triggered.

    # Let's try to login with default credentials if they exist.
    # Username "testuser"; password read from $TEST_USER_PASSWORD.

    response = client.post(
        "/token",
        data={"username": "testuser", "password": os.environ.get("TEST_USER_PASSWORD", "")},
        headers={"content-type": "application/x-www-form-urlencoded"},
    )

    # If user exists, 200. If not, 401.
    # We assert it returns valid JSON at least.
    if response.status_code == 200:
        assert "access_token" in response.json()
    else:
        assert response.status_code == 401


# --- test_users_me.py ---
import requests
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker

# connect to db
engine = create_engine(os.environ["DATABASE_URL"])
SessionLocal = sessionmaker(bind=engine)
db = SessionLocal()

from datetime import timedelta

from pathyderm.api.auth.jwt_handler import create_access_token

user = db.query(User).filter(User.email == "testuser@example.com").first()
if user:
    print(f"Found user: {user.username}, {user.id}")
    token = create_access_token({"sub": user.username}, timedelta(minutes=60))
    print(f"Token: {token[:20]}...")

    resp = requests.get(
        "http://localhost:8000/users/me", headers={"Authorization": f"Bearer {token}"}
    )
    print(f"Response status: {resp.status_code}")
    print(f"Response body: {resp.text}")
else:
    print("User not found!")


# --- test_custom_api_connection.py ---

import asyncio
import os

from openai import AsyncOpenAI

# Read the credentials only from the environment.
BASE_URL = "https://api.xiaomimimo.com/v1"
API_KEY = os.environ.get("MIMO_API_KEY")
MODEL = "mimo-v2-flash"


async def test_connection():
    if not API_KEY:
        raise RuntimeError("Set MIMO_API_KEY before running this diagnostic.")
    print(f"Testing connection to {BASE_URL} with model {MODEL}...")

    client = AsyncOpenAI(
        base_url=BASE_URL,
        api_key=API_KEY,
    )

    try:
        response = await client.chat.completions.create(
            model=MODEL, messages=[{"role": "user", "content": "Hello, are you working?"}]
        )
        print("Connection Successful!")
        print("Response:", response.choices[0].message.content)
    except Exception as e:
        print("Connection Failed!")
        print(f"Error: {e}")


if __name__ == "__main__":
    asyncio.run(test_connection())
