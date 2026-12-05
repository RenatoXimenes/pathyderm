from pathyderm.ingestion.parsing import (
    _infer_entity_type,
    _is_noise_entity_name,
    _normalize_entity_name,
    _normalize_keywords,
    _sanitize_llm_text,
)
from pathyderm.lib.prompts import GRAPH_FIELD_SEP, PROMPTS
from pathyderm.lib.utils import (
    clean_str,
    is_float_regex,
    remove_accents,
    split_string_by_multi_markers,
)


async def _handle_single_entity_extraction(
    record_attributes: list[str],
    chunk_key: str,
    allowed_entity_types: list[str] | None = None,
):
    if len(record_attributes) < 4 or clean_str(record_attributes[0]).lower() != "entity":
        return None

    entity_name = _sanitize_llm_text(clean_str(record_attributes[1].upper()))
    if not entity_name.strip():
        return None

    entity_type = remove_accents(clean_str(record_attributes[2].upper()))
    entity_name = _normalize_entity_name(entity_name)
    entity_description = _sanitize_llm_text(clean_str(record_attributes[3]))
    entity_source_id = chunk_key

    if allowed_entity_types:
        allowed_types = {remove_accents(clean_str(t).upper()) for t in allowed_entity_types}
    else:
        allowed_types = {
            remove_accents(clean_str(t["name"]).upper())
            for t in PROMPTS.get("DEFAULT_ENTITY_TYPES", [])
            if isinstance(t, dict) and t.get("name")
        }

    inferred_type = _infer_entity_type(entity_name, entity_type)
    if entity_type not in allowed_types and inferred_type in allowed_types:
        entity_type = inferred_type
    if entity_type in {"OUTROS", "UNKNOWN"} and inferred_type in allowed_types:
        entity_type = inferred_type
    if entity_type not in allowed_types:
        return None
    if _is_noise_entity_name(entity_name, entity_type=entity_type):
        return None
    # CONCEITO_TECNICO requires at least 2 words to avoid trivial terms
    if entity_type == "CONCEITO_TECNICO" and len(entity_name.split()) < 2:
        return None

    confidence = 1.0
    if len(record_attributes) > 4 and is_float_regex(clean_str(record_attributes[4])):
        confidence = float(clean_str(record_attributes[4]))
    confidence = max(0.0, min(confidence, 1.0))

    entity_page = None
    if len(record_attributes) > 5:
        page_str = clean_str(record_attributes[5])
        if page_str.isdigit():
            entity_page = int(page_str)

    result = {
        "entity_name": entity_name,
        "entity_type": entity_type,
        "description": entity_description,
        "source_id": entity_source_id,
        "confidence": confidence,
    }
    if entity_page:
        result["page_number"] = [entity_page]
    return result


async def _handle_single_relationship_extraction(
    record_attributes: list[str],
    chunk_key: str,
):
    if len(record_attributes) < 5 or clean_str(record_attributes[0]).lower() != "relationship":
        return None

    source = _sanitize_llm_text(clean_str(record_attributes[1].upper()))
    target = _sanitize_llm_text(clean_str(record_attributes[2].upper()))
    source = _normalize_entity_name(source)
    target = _normalize_entity_name(target)
    edge_description = _sanitize_llm_text(clean_str(record_attributes[3]))

    raw_keywords = _sanitize_llm_text(clean_str(record_attributes[4]))
    edge_source_id = chunk_key

    if not source or not target or source == target:
        return None
    if _is_noise_entity_name(source) or _is_noise_entity_name(target):
        return None
    if not edge_description:
        edge_description = f"{source} related to {target}"

    normalized_keywords = _normalize_keywords(raw_keywords)
    edge_keywords = "RELATIONSHIP"
    edge_type = "RELATED"
    if normalized_keywords:
        edge_keywords = ",".join(normalized_keywords)
        # Normalize edge_type aggressively: remove accents, keep only alphanum, join with _
        raw_type = remove_accents(normalized_keywords[0].upper())
        # Strip all non-alphanumeric, collapse to single underscores
        import re as _re

        edge_type = _re.sub(r"[^A-Z0-9]+", "_", raw_type).strip("_") or "RELATED"

    weight = 1.0
    if len(record_attributes) > 5 and is_float_regex(clean_str(record_attributes[5])):
        weight = float(clean_str(record_attributes[5]))
    weight = max(1.0, min(weight, 10.0))

    relationship_page = None
    if len(record_attributes) > 6:
        page_str = clean_str(record_attributes[6])
        if page_str.isdigit():
            relationship_page = int(page_str)

    result = {
        "src_id": source,
        "tgt_id": target,
        "weight": weight,
        "description": edge_description,
        "keywords": edge_keywords,
        "type": edge_type,
        "source_id": edge_source_id,
        "confidence": weight,
    }
    if relationship_page:
        result["page_number"] = [relationship_page]
    return result


async def _handle_single_keywords_extraction(
    record_attributes: list[str],
    chunk_key: str,
):
    if len(record_attributes) < 2 or clean_str(record_attributes[0]).lower() != "content_keywords":
        return None
    keywords = split_string_by_multi_markers(record_attributes[1], [GRAPH_FIELD_SEP, ","])
    return [clean_str(k) for k in keywords if clean_str(k)]


async def _handle_single_language_extraction(
    record_attributes: list[str],
    chunk_key: str,
):
    if len(record_attributes) < 2 or clean_str(record_attributes[0]).lower() != "language":
        return None
    return clean_str(record_attributes[1])
