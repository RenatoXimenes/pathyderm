import json
import logging
import os
from typing import Any

_LOGGER_NAME = "PathRAG_Citation"


def get_citation_logger() -> logging.Logger:
    logger = logging.getLogger(_LOGGER_NAME)
    logger.setLevel(logging.DEBUG)
    logger.propagate = False

    if logger.handlers:
        return logger

    logs_dir = os.path.join(os.getcwd(), "logs")
    os.makedirs(logs_dir, exist_ok=True)
    log_path = os.path.join(logs_dir, "citefix.log")

    fh = logging.FileHandler(log_path, encoding="utf-8")
    fh.setLevel(logging.DEBUG)
    formatter = logging.Formatter("%(asctime)s - %(levelname)s - %(message)s")
    fh.setFormatter(formatter)
    logger.addHandler(fh)
    return logger


def _clip_text(value: str, limit: int = 240) -> str:
    value = value.replace("\n", " ").replace("\r", " ")
    value = " ".join(value.split())
    if len(value) <= limit:
        return value
    return value[: limit - 3] + "..."


def _serialize(value: Any, *, limit: int = 240, depth: int = 0) -> Any:
    if depth > 3:
        return "<max-depth>"
    if value is None or isinstance(value, (int, float, bool)):
        return value
    if isinstance(value, str):
        return _clip_text(value, limit=limit)
    if isinstance(value, dict):
        result = {}
        for idx, (k, v) in enumerate(value.items()):
            if idx >= 40:
                result["..."] = f"+{len(value) - 40} keys"
                break
            result[str(k)] = _serialize(v, limit=limit, depth=depth + 1)
        return result
    if isinstance(value, (list, tuple, set)):
        seq = list(value)
        result = [_serialize(v, limit=limit, depth=depth + 1) for v in seq[:25]]
        if len(seq) > 25:
            result.append(f"... (+{len(seq) - 25} items)")
        return result
    return _clip_text(str(value), limit=limit)


def summarize_source_item(item: dict[str, Any] | None) -> dict[str, Any] | None:
    if not item:
        return None
    meta = item.get("meta") if isinstance(item.get("meta"), dict) else {}
    return {
        "id": item.get("id"),
        "citation_id": item.get("citation_id"),
        "document_id": item.get("document_id"),
        "full_doc_id": item.get("full_doc_id"),
        "chunk_id": item.get("chunk_id"),
        "filename": item.get("filename") or item.get("source_filename") or item.get("source"),
        "page_number": item.get("page_number") or item.get("page"),
        "start_line": item.get("start_line")
        if item.get("start_line") is not None
        else meta.get("start_line"),
        "end_line": item.get("end_line")
        if item.get("end_line") is not None
        else meta.get("end_line"),
        "content_preview": _clip_text(
            str(
                item.get("content") or item.get("content_preview") or meta.get("description") or ""
            ),
            limit=180,
        ),
    }


def summarize_registry(registry: Any, limit: int = 20) -> list[dict[str, Any]]:
    if not registry:
        return []
    rows = []
    for idx, record in enumerate(registry):
        if idx >= limit:
            rows.append({"...": f"+{len(registry) - limit} records"})
            break
        rows.append(
            {
                "evidence_id": getattr(record, "evidence_id", None),
                "document_id": getattr(record, "document_id", None),
                "full_doc_id": getattr(record, "full_doc_id", None),
                "chunk_id": getattr(record, "chunk_id", None),
                "filename": getattr(record, "filename", None),
                "page": getattr(record, "page", None),
                "start_line": getattr(record, "start_line", None),
                "end_line": getattr(record, "end_line", None),
                "retriever": getattr(record, "retriever", None),
                "score": getattr(record, "score", None),
            }
        )
    return rows


def log_citation_event(event: str, level: str = "info", **payload: Any) -> None:
    logger = get_citation_logger()
    safe_payload = {k: _serialize(v) for k, v in payload.items()}
    message = (
        f"[CitationTrace] {event} | {json.dumps(safe_payload, ensure_ascii=False, sort_keys=True)}"
    )
    log_method = getattr(logger, level.lower(), logger.info)
    log_method(message)
