import json
from pathlib import Path

from pathyderm.db.orm import UserSettings
from pathyderm.lib.paths import PROJECT_ROOT

SCIFACT_DIR = PROJECT_ROOT / "data" / "benchmarks" / "scifact"
BENCHMARK_DATASETS_DIR = PROJECT_ROOT / "data" / "benchmarks" / "benchmark_datasets"
REPORTS_DIR = PROJECT_ROOT / "reports"
BEIR_DIR = PROJECT_ROOT / "data" / "benchmarks" / "beir"
PUBLIC_SOURCES_FILE = PROJECT_ROOT / "data" / "benchmarks" / "meta" / "public_rank_sources.json"
ADAPTERS_FILE = PROJECT_ROOT / "data" / "benchmarks" / "meta" / "adapters.json"
BEIR_DENSE_CSV_URL = "https://docs.google.com/spreadsheets/d/1L8aACyPaXrL8iEelJLGqlMqXKPX2oSP_R10pZoy77Ns/export?format=csv&gid=0"


def _safe_tail(text: str, max_chars: int = 4000) -> str:
    if not text:
        return ""
    return text[-max_chars:]


def _parse_float_or_none(value: object) -> float | None:
    if value is None:
        return None
    s = str(value).strip()
    if not s:
        return None
    try:
        return float(s)
    except Exception:
        return None


def _iter_jsonl(path: Path):
    with path.open("r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                yield json.loads(line)
            except Exception:
                continue


def _is_valid_beir_dataset(dataset_dir: Path) -> bool:
    corpus = dataset_dir / "corpus.jsonl"
    queries = dataset_dir / "queries.jsonl"
    qrels_dir = dataset_dir / "qrels"
    if not corpus.exists() or not queries.exists() or not qrels_dir.exists():
        return False
    return any((qrels_dir / f"{s}.tsv").exists() for s in ["train", "test", "dev"])


def _resolve_dataset_dir(dataset_name: str) -> Path:
    if dataset_name == "scifact":
        return SCIFACT_DIR
    candidate = BENCHMARK_DATASETS_DIR / dataset_name
    return candidate


def _get_user_api_credentials(settings: UserSettings | None) -> tuple[str, str]:
    if settings is None:
        raise ValueError("User settings not found")

    if settings.openai_api_key:
        return settings.openai_api_key, "https://api.openai.com/v1"

    if settings.custom_api_key:
        base = settings.custom_api_base_url or "https://api.openai.com/v1"
        return settings.custom_api_key, base

    raise ValueError(
        "No OpenAI-compatible API key found. Configure openai_api_key or custom_api_key in Settings."
    )
