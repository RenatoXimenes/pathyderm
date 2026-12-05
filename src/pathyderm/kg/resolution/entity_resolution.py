from pathyderm.lib.prompts import PROMPTS
from pathyderm.lib.utils import logger

from .analysis_ops import (
    analyze_deduplication as _analyze_deduplication_impl,
)
from .analysis_ops import (
    run_deterministic_deduplication as _run_deterministic_deduplication_impl,
)
from .merge_ops import (
    apply_merges as _apply_merges_impl,
)
from .merge_ops import (
    merge_nodes as _merge_nodes_impl,
)

# Prompt for deduplication
PROMPTS[
    "entity_resolution_check"
] = """You are an expert data analyst and graph database maintainer.
I will provide a list of entity pairs (Candidate A vs Candidate B) with their extracted descriptions.
Your task is to determine if they refer to the EXACT SAME real-world entity and should be merged.

CRITICAL WARNING: The descriptions were extracted by an AI and may contain errors, hallucinations, or accidentally describe a completely different entity. 
For example, if Entity A's name is a Person, but its description describes a Company (Entity B), DO NOT MERGE THEM. The name of the entity is the primary source of truth.

Criteria for "YES":
- They are obvious synonyms or acronyms of each other (e.g., "EBSERH" and "Empresa Brasileira de Serviços Hospitalares").
- They differ only by slight spelling variants, casing, or punctuation (e.g., "John Doe" and "doe, john").
- They are the exact same concept, and the context/description confirms they are identical without contradiction.

Criteria for "NO":
- The NAMES refer to completely distinct entities (e.g., "John" vs "Apple Inc."), even if their descriptions mention each other.
- They are distinct entities of the same type (e.g., "Federal Court" vs "State Court").
- They are related but not the same (e.g., "iPhone 13" vs "iPhone 13 Pro").
- One is a broad category and the other is a specific instance (e.g., "Apple" vs "Technology Company").
- If one entity is a person and the other is an organization/place, they CANNOT be the same.
- They contain conflicting specific numbers, percentages, values, or dates (e.g., "20% insalubridade" vs "40% insalubridade").

Return a JSON list of PAIR IDs that should be merged.

Input:
{pairs}

Output Format:
["id_pair_1", "id_pair_3"] (Only return IDs of matches)
"""

import re


# Normalization Helpers
def normalize_date(text: str) -> str | None:
    # Match dd/mm/yyyy or dd-mm-yyyy
    match_br = re.search(r"(\d{2})[-/](\d{2})[-/](\d{4})", text)
    if match_br:
        return f"{match_br.group(1)}/{match_br.group(2)}/{match_br.group(3)}"

    # Match yyyy-mm-dd
    match_iso = re.search(r"(\d{4})[-/](\d{2})[-/](\d{2})", text)
    if match_iso:
        return f"{match_iso.group(3)}/{match_iso.group(2)}/{match_iso.group(1)}"
    return None


def normalize_cpf(text: str) -> str | None:
    # Match CPF pattern: 3 digits, dot?, 3 digits, dot?, 3 digits, dash?, 2 digits
    # Strict check: must look like a CPF structure
    clean = re.sub(r"[^\d]", "", text)
    if len(clean) == 11:
        # Check if original text had CPF formatting chars or was just digits
        # If it's just a number 12345678901, it might be a CPF.
        # But to be safe, we only normalize if it matches the pattern loosely or is explicitly identified?
        # User said: "cpf must be exact, only the point can change"
        # So 000.000.000-00 == 00000000000 (tax-ID style identifiers)
        if re.search(r"\d{3}[\.]?\d{3}[\.]?\d{3}[-]?\d{2}", text):
            return clean
    return None


def normalize_rg(text: str) -> str | None:
    # RG is variable length, usually 7-9 digits, sometimes X at end.
    # Pattern: digits, dots, dash, digit/X
    # 1.234.567-X
    if re.search(r"\d{1,2}[\.]?\d{3}[\.]?\d{3}[-]?[0-9X]", text, re.IGNORECASE):
        clean = re.sub(r"[^\dXx]", "", text).upper()
        return clean
    return None


def normalize_phone(text: str) -> str | None:
    # Phone: +55 (61) 91234-5678
    # Min length 10 (2 DDD + 8 num), Max 13 (2 country + 2 DDD + 9 num)
    if re.search(r"(?:\+?55)?\s?(?:\(?\d{2}\)?)\s?\d{4,5}[-]?\d{4}", text):
        clean = re.sub(r"[^\d]", "", text)
        return clean
    return None


def normalize_plural_pt(text: str) -> str:
    """
    Normalizes Portuguese plurals to singular form using regex rules.
    This is a heuristic approach and may not cover all cases, but handles common ones.
    """
    text = text.lower().strip()

    # Convert -ões to -ão (e.g., “estações” to “estação”).
    if text.endswith("ões"):
        return text[:-3] + "ão"

    # Convert -ais to -al (e.g., “jornais” to “jornal”).
    if text.endswith("ais"):
        return text[:-3] + "al"

    # Convert -eis to -el (e.g., “papeis” to “papel”).
    if text.endswith("eis"):
        return text[:-3] + "el"

    # Words ending in -is -> -il (e.g., barris -> barril)
    if text.endswith("is") and not text.endswith("ais") and not text.endswith("eis"):
        return text[:-2] + "il"

    # Words ending in -ns -> -m (e.g., nuvens -> nuvem)
    if text.endswith("ns"):
        return text[:-2] + "m"

    # Words ending in -res -> -r (e.g., flores -> flor)
    if text.endswith("res"):
        return text[:-2] + "r"

    # Words ending in -zes -> -z (e.g., luzes -> luz)
    if text.endswith("zes"):
        return text[:-3] + "z"

    # Standard plural -s (e.g., casas -> casa)
    # Be careful not to strip 's' from words naturally ending in 's' (like bus, pencil),
    # but those are harder to detect without a dictionary.
    # For now, we apply this rule last as a catch-all for simple plurals.
    if text.endswith("s") and not text.endswith("ss") and not text.endswith("us"):
        return text[:-1]

    return text


def get_normalized_key(text: str) -> str:
    # Strip acronyms after explicit separators BEFORE we lose the separator context:
    # "LONG ENTITY NAME - ABC" → "LONG ENTITY NAME"
    # "LONG ENTITY NAME / ABC" → "LONG ENTITY NAME"
    # Only matches when there's a clear separator (-, –, —, /) followed by a short all-caps word.
    text = re.sub(r"\s*[\-\u2013\u2014/]\s*[A-Z]{2,10}\s*$", "", text)

    # Strip parenthetical acronyms: "LONG ENTITY NAME (ABC)" → "LONG ENTITY NAME"
    text = re.sub(r"\s*\([A-Z]{2,10}\)\s*$", "", text)

    # Normalize unicode dashes/hyphens to standard hyphen
    text = text.replace("\u2013", "-").replace("\u2014", "-").replace("\u2212", "-")
    # Collapse hyphens with surrounding spaces into a single space
    text = re.sub(r"\s*-\s*", " ", text)
    # Normalize whitespace
    text = " ".join(text.split())

    # Try specific normalizers first

    # Date
    date_norm = normalize_date(text)
    if date_norm:
        return f"DATE:{date_norm}"

    # CPF
    cpf_norm = normalize_cpf(text)
    if cpf_norm:
        return f"CPF:{cpf_norm}"

    # RG
    rg_norm = normalize_rg(text)
    if rg_norm:
        return f"RG:{rg_norm}"

    # Phone
    phone_norm = normalize_phone(text)
    if phone_norm:
        return f"PHONE:{phone_norm}"

    # Fallback: standard normalization — words and numbers only
    from pathyderm.lib.utils import remove_accents

    # STEP 1: Remove ordinal/degree symbols BEFORE Unicode normalization.
    # These 4 chars look visually identical but NFKD treats them differently:
    #   º (U+00BA MASCULINE ORDINAL) → 'o' (letter)
    #   ° (U+00B0 DEGREE SIGN)       → '°' (unchanged!)
    #   ⁰ (U+2070 SUPERSCRIPT ZERO)  → '0' (digit)
    #   ª (U+00AA FEMININE ORDINAL)   → 'a' (letter)
    # Stripping them first prevents NFKD from creating divergent keys.
    text = (
        text.replace("\u2070", "").replace("\u00ba", "").replace("\u00b0", "").replace("\u00aa", "")
    )

    # STEP 2: Remove accents via NFKD + strip combining marks
    clean = remove_accents(text.lower())

    # STEP 3: Keep ONLY letters and digits — strip all punctuation/symbols.
    # This ensures variations like "N° 13.467" vs "Nº 13.467" vs "N 13467"
    # all produce the same dedup key.
    clean = re.sub(r"[^a-z0-9]+", " ", clean)
    clean = " ".join(clean.split())

    # Apply plural normalization ONLY for multi-word strings.
    # Single words (e.g. "MARCOS", "JOHN", "LUCAS") are typically proper names,
    # not plurals, and singularizing them destroys the dedup key.
    if " " in clean:
        clean = normalize_plural_pt(clean)

    return clean


class EntityResolutionPipeline:
    def __init__(self, knwoledge_graph, system_prompts=None):
        self.kg = knwoledge_graph
        self.entities_vdb = knwoledge_graph.entities_vdb
        self.graph_storage = knwoledge_graph.chunk_entity_relation_graph
        self.llm_func = knwoledge_graph.llm_model_func
        self.system_prompts = system_prompts or {}
        try:
            from spellchecker import SpellChecker

            self.spell = SpellChecker(language="pt")
        except ImportError:
            logger.warning("pyspellchecker not found. Deterministic deduplication will be limited.")
            self.spell = None

    def _normalize_key(self, text: str) -> str:
        return get_normalized_key(text)

    def _pick_best_candidate(self, candidates):
        best = candidates[0]
        if self.spell:
            valid_candidates = [c for c in candidates if self.spell.known([c[0].lower()])]
            if valid_candidates:
                best = valid_candidates[0]
        return best[1]

    async def run_deterministic_deduplication(self):
        return await _run_deterministic_deduplication_impl(self)

    async def analyze_deduplication(
        self, threshold: float = 0.9, batch_size: int = 20, mode: str = "hybrid"
    ):
        return await _analyze_deduplication_impl(self, threshold, batch_size, mode)

    async def apply_merges(self, merges: list[dict[str, str]]):
        return await _apply_merges_impl(self, merges)

    async def merge_nodes(self, keep_id, drop_id):
        return await _merge_nodes_impl(self, keep_id, drop_id)
