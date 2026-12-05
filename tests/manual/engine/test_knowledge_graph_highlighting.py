import os

from dotenv import load_dotenv

load_dotenv()


import requests


def test_kg_highlight():
    url = "http://localhost:8000/knowledge-graph/query"
    # Assuming we need a token. Let's try to get one or use a known user.
    # For simplicity, I'll assume the API might allow some local testing or I'll need to login first.

    login_url = "http://localhost:8000/token"
    login_data = {"username": "testuser", "password": os.environ.get("TEST_USER_PASSWORD", "")}

    try:
        # FastAPI OAuth2PasswordRequestForm expects data as form-encoded
        response = requests.post(login_url, data=login_data)
        if response.status_code == 200:
            token = response.json().get("access_token")
            headers = {"Authorization": f"Bearer {token}"}
        else:
            print(f"Login failed: {response.status_code} - {response.text}")
            return

        # Test query
        query_data = {"query": ""}  # Empty query to get all nodes
        response = requests.post(url, json=query_data, headers=headers)

        if response.status_code == 200:
            data = response.json()
            nodes = data.get("nodes", [])
            print(f"Total nodes: {len(nodes)}")
            print("First 10 node labels:")
            for n in nodes[:10]:
                print(f"  - {n['label']}")

            if nodes:
                search_term = nodes[0]["label"]
                print(f"\nTesting highlighting with term: '{search_term}'")
                query_data = {"query": search_term}
                response = requests.post(url, json=query_data, headers=headers)
                data = response.json()
                nodes = data.get("nodes", [])
                edges = data.get("edges", [])

                highlighted_nodes = [n for n in nodes if n.get("highlighted")]
                highlighted_edges = [e for e in edges if e.get("highlighted")]

                print(f"Highlighted nodes: {len(highlighted_nodes)}")
                print(f"Highlighted edges: {len(highlighted_edges)}")

                if len(highlighted_nodes) > 0:
                    print("\nSUCCESS: Highlighting logic is working in the backend!")
                else:
                    print("\nWARNING: No highlights found even for an existing node label.")
        else:
            print(f"Query failed: {response.status_code} - {response.text}")

    except Exception as e:
        print(f"Error: {e}")


if __name__ == "__main__":
    test_kg_highlight()
