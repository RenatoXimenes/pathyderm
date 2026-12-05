import json


def load_json(filepath):
    with open(filepath) as f:
        return json.load(f)


def main():
    pathrag_file = "relatorio_pathrag_200q_autok_20260506_013150.json"
    rag_file = "relatorio_rag_200q_autok_20260506_020831.json"

    p_data = load_json(pathrag_file)
    r_data = load_json(rag_file)

    p_details = p_data.get("details", [])
    r_details = r_data.get("details", [])

    pathrag_dict = {item["q"]: item for item in p_details}
    rag_dict = {item["q"]: item for item in r_details}

    pathrag_wins = []
    rag_wins = []
    both_wrong = []
    both_correct = []

    for q_text, p_item in pathrag_dict.items():
        r_item = rag_dict.get(q_text)
        if not r_item:
            continue

        p_correct = p_item.get("is_correct", False)
        r_correct = r_item.get("is_correct", False)

        if p_correct and not r_correct:
            pathrag_wins.append((q_text, p_item, r_item))
        elif r_correct and not p_correct:
            rag_wins.append((q_text, p_item, r_item))
        elif not p_correct and not r_correct:
            both_wrong.append((q_text, p_item, r_item))
        else:
            both_correct.append((q_text, p_item, r_item))

    print(f"PathRAG Wins: {len(pathrag_wins)}")
    print(f"RAG Wins: {len(rag_wins)}")
    print(f"Both Wrong: {len(both_wrong)}")
    print(f"Both Correct: {len(both_correct)}")

    print("\n--- RAG Wins (PathRAG falhou, RAG acertou) ---")
    for q_text, p_item, r_item in rag_wins:
        print(f"\nQ: {q_text}")
        print(f"Gabarito: {p_item.get('expected')}")
        print(f"PathRAG respondeu (ERRO):\n{p_item.get('got')}")
        print(f"PathRAG Feedback:\n{p_item.get('feedback')}")
        print(f"---\nRAG respondeu (ACERTO):\n{r_item.get('got')}")


if __name__ == "__main__":
    main()
