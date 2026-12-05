import os
import sys

import requests

# Add src to path
sys.path.append(os.path.abspath(os.path.join(os.path.dirname(__file__), "../src")))

from pathyderm.api.auth.jwt_handler import get_password_hash
from pathyderm.db.orm import SessionLocal, User

API_URL = "http://localhost:8000"
USERNAME = "e2e_test_user"
PASSWORD = "password123"


def create_test_user():
    db = SessionLocal()
    try:
        user = db.query(User).filter(User.username == USERNAME).first()
        if not user:
            print(f"Creating test user: {USERNAME}")
            hashed_password = get_password_hash(PASSWORD)
            user = User(
                username=USERNAME, email="testuser@example.com", hashed_password=hashed_password
            )
            db.add(user)
            db.commit()
        else:
            print(f"Test user {USERNAME} already exists")
    finally:
        db.close()


def get_token():
    response = requests.post(f"{API_URL}/token", data={"username": USERNAME, "password": PASSWORD})
    if response.status_code != 200:
        print(f"Failed to login: {response.text}")
        sys.exit(1)
    return response.json()["access_token"]


def test_folders_e2e():
    create_test_user()
    token = get_token()
    headers = {"Authorization": f"Bearer {token}"}

    print("1. Creating Folder...")
    folder_name = "Test Folder E2E"
    response = requests.post(f"{API_URL}/folders", json={"name": folder_name}, headers=headers)
    if response.status_code != 200:
        print(f"Failed to create folder: {response.text}")
        return
    folder = response.json()
    folder_id = folder["id"]
    print(f"   Folder created: ID {folder_id}, Name {folder['name']}")

    print("\n2. Uploading Document to Folder...")
    # Create a dummy file
    with open("test_doc_e2e.txt", "w") as f:
        f.write("This is a test document inside a folder for E2E verification.")

    with open("test_doc_e2e.txt", "rb") as f:
        files = {"file": f}
        data = {"folder_id": folder_id}
        response = requests.post(
            f"{API_URL}/documents/upload", files=files, data=data, headers=headers
        )

    if response.status_code != 200:
        print(f"Failed to upload document: {response.text}")
        return
    doc = response.json()
    doc_id = doc["id"]
    print(f"   Document uploaded: ID {doc_id}")

    print("\n3. Verifying Document in Folder...")
    response = requests.get(
        f"{API_URL}/documents", params={"folder_id": folder_id}, headers=headers
    )
    docs = response.json()["documents"]
    found = any(d["id"] == doc_id for d in docs)
    if found:
        print("   Success: Document found in folder list.")
    else:
        print("   FAILURE: Document not found in folder list.")

    print("\n4. Creating Chat Thread...")
    response = requests.post(
        f"{API_URL}/chats/threads", json={"title": "E2E Test Thread"}, headers=headers
    )
    thread = response.json()
    thread_uuid = thread["uuid"]
    print(f"   Thread created: {thread_uuid}")

    print("\n5. Sending Message with Folder Context...")
    # We expect this to fail if the RAG instance isn't ready or if the doc isn't processed yet,
    # but we are testing the API contract here.
    payload = {
        "message": "What is in the test document?",
        "folder_id": folder_id,
        "search_context": "hybrid",
    }
    response = requests.post(f"{API_URL}/chats/chat/{thread_uuid}", json=payload, headers=headers)
    if response.status_code == 200:
        print("   Success: Chat request with folder_id accepted.")
        print(f"   Response: {response.json()['message']}")  # User message
    else:
        print(f"   FAILURE: Chat request failed: {response.text}")

    print("\n6. Deleting Folder...")
    response = requests.delete(f"{API_URL}/folders/{folder_id}", headers=headers)
    if response.status_code == 200:
        print("   Folder deleted successfully.")
    else:
        print(f"   Failed to delete folder: {response.text}")

    print("\n7. Verifying Cleanup...")
    # Verify doc is gone
    response = requests.get(f"{API_URL}/documents/{doc_id}", headers=headers)
    if response.status_code == 404:
        print("   Success: Document deleted (404 Not Found).")
    else:
        print(f"   FAILURE: Document still exists or other error: {response.status_code}")

    # Cleanup file
    if os.path.exists("test_doc_e2e.txt"):
        os.remove("test_doc_e2e.txt")


if __name__ == "__main__":
    test_folders_e2e()
