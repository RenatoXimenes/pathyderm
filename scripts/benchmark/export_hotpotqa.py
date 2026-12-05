import json

from pathyderm.evaluation.adapters.hotpotqa import load_hotpotqa


def main():
    samples = load_hotpotqa(split="validation", limit=500)
    perguntas = []
    for s in samples:
        perguntas.append({"pergunta": s.question, "solucao": s.answer})

    out_data = {
        "documentos": [{"processo": "hotpotqa", "paginas": [{"pagina": 1, "perguntas": perguntas}]}]
    }

    out_path = "benchmark/datasets/hotpotqa_500.json"
    with open(out_path, "w", encoding="utf-8") as f:
        json.dump(out_data, f, ensure_ascii=False, indent=2)
    print(f"Saved {len(perguntas)} samples to {out_path}")


if __name__ == "__main__":
    main()
