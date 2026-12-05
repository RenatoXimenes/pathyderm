import json
from pathlib import Path


def extract_dataset(domain, base_dir):
    jsonl_path = Path(base_dir) / f"{domain}.jsonl"
    if not jsonl_path.exists():
        print(f"Skipping {domain}, not found.")
        return

    out_dir = Path(base_dir) / "extracted" / domain
    docs_dir = out_dir / "documents"
    docs_dir.mkdir(parents=True, exist_ok=True)

    questions = []

    with open(jsonl_path, encoding="utf-8") as f:
        for i, line in enumerate(f):
            data = json.loads(line)

            # Extract document (context)
            ctx_id = data.get("context_id", data.get("_id", f"doc_{i}"))
            # Sanitize filename
            safe_id = "".join(
                [c for c in ctx_id if c.isalpha() or c.isdigit() or c == "_"]
            ).rstrip()
            if not safe_id:
                safe_id = f"doc_{i}"

            doc_path = docs_dir / f"{safe_id}.txt"

            # Only write document if it doesn't exist (handle multiple questions per doc)
            if not doc_path.exists():
                with open(doc_path, "w", encoding="utf-8") as out_f:
                    out_f.write(data.get("context", ""))

            # Extract question
            q = {
                "id": f"{domain}_{i}",
                "question": data.get("input", ""),
                "gold_answer": data.get("answers", [""])[0] if data.get("answers") else "",
                "context_file": f"{safe_id}.txt",
            }
            questions.append(q)

    # Save questions
    with open(out_dir / "questions.json", "w", encoding="utf-8") as f:
        json.dump({"domain": domain, "questions": questions}, f, indent=2, ensure_ascii=False)

    print(
        f"[{domain}] Extracted {len(questions)} questions and {len(list(docs_dir.glob('*.txt')))} documents."
    )


base_dir = "./benchmark/academic/ultradomain"
for domain in ["legal", "history", "biology", "cs", "agriculture", "mix"]:
    extract_dataset(domain, base_dir)
