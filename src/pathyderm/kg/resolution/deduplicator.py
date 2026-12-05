import re
import unicodedata
from collections.abc import Awaitable, Callable

STOPWORDS = {
    "de",
    "do",
    "da",
    "dos",
    "das",
    "e",
    "o",
    "a",
    "os",
    "as",
    "em",
    "no",
    "na",
    "nos",
    "nas",
}


def normalize_entity(name: str) -> str:
    """Lowercases, removes extra spaces, diacritics, and standardizes separation."""
    if not name:
        return ""
    # Unicode normalize
    n = unicodedata.normalize("NFKD", name.lower()).encode("ASCII", "ignore").decode("utf-8")
    # Replace anything non-alphanumeric with a space
    n = re.sub(r"[^a-z0-9]", " ", n)
    # Collapse multiple spaces
    n = re.sub(r"\s+", " ", n).strip()
    return n


def remove_stopwords(name: str) -> str:
    """Removes common Portuguese stop words for a flatter string comparison."""
    words = name.split()
    return " ".join([w for w in words if w not in STOPWORDS])


def get_base_normalized(name: str) -> str:
    """Returns normalized name without stopwords for lexical ID comparison."""
    norm = normalize_entity(name)
    return remove_stopwords(norm)


def generate_acronym(name: str) -> str:
    """Generates an acronym for the entity name."""
    norm = normalize_entity(name)
    words = norm.split()
    # E.g. "strategic management institute" -> words=["institute", "de", "gestao", "strategic"]
    # We ignore stopwords and words shorter than 3 letters
    acro = []
    for w in words:
        if w not in STOPWORDS and len(w) >= 3:
            acro.append(w[0])
    return "".join(acro).upper()


def are_lexically_identical(node_a: str, node_b: str) -> bool:
    """Rule 1: Exact matches after normalization and stopping."""
    a_norm = get_base_normalized(node_a)
    b_norm = get_base_normalized(node_b)
    # Direct match
    if a_norm == b_norm and a_norm != "":
        return True

    # Check if one contains the other perfectly combined (like "LONG ENTITY NAME - ABC")
    # if it just appended the acronym.
    # Ex: A = "long entity name", B = "long entity name abc"
    if a_norm in b_norm and len(b_norm.replace(a_norm, "").strip()) < 8:
        pass  # Could be close, handled by Jaccard if needed

    return False


def is_acronym_match(node_a: str, node_b: str) -> bool:
    """Rule 2: Check if one is a valid acronym of the other."""
    norm_a = normalize_entity(node_a)
    norm_b = normalize_entity(node_b)

    # Check which is shorter
    if len(norm_a) < len(norm_b):
        short_node, long_node = node_a, node_b
    else:
        short_node, long_node = node_b, node_a

    short_norm = normalize_entity(short_node)

    # Needs to be a single word (no spaces) to be an acronym typically
    if " " in short_norm:
        return False

    long_acro = generate_acronym(long_node).lower()

    if long_acro and long_acro == short_norm:
        return True

    return False


def compute_jaccard_similarity(node_a: str, node_b: str) -> float:
    """Rule 3: Lexical Subsets / Overlap."""
    a_words = set(get_base_normalized(node_a).split())
    b_words = set(get_base_normalized(node_b).split())

    if not a_words or not b_words:
        return 0.0

    intersection = a_words.intersection(b_words)
    union = a_words.union(b_words)

    return len(intersection) / len(union)


async def llm_judge(
    node_a: str, node_b: str, desc_a: str, desc_b: str, llm_func: Callable[[str], Awaitable[str]]
) -> bool:
    """Rule 4: Semantic Validator using LLM (The Judge)."""
    prompt = f"""You are an Entity Resolution engine for a Knowledge Graph.
Are the following two entities exactly the same real-world organization, concept, or entity? 
Respond ONLY with "YES" or "NO".

Entity A: {node_a}
Description A: {desc_a[:300]}

Entity B: {node_b}
Description B: {desc_b[:300]}

Are they the same?
"""
    try:
        response = await llm_func(prompt)
        text = response.strip().upper()
        if "YES" in text or "SIM" in text:
            return True
        return False
    except Exception:
        # Fallback to safe
        return False


async def evaluate_pair(node_a: str, node_b: str, desc_a: str, desc_b: str, llm_func=None) -> bool:
    """
    Evaluates a pair and returns True if they should be merged.
    """
    # 1. Deterministic Lexical Check
    if are_lexically_identical(node_a, node_b):
        return True

    # 2. Deterministic Acronym Check
    if is_acronym_match(node_a, node_b):
        return True

    # 3. High Lexical Overlap Control (e.g. typos, "DISTRITO" vs "DISTINTO" might give high Jaccard if many words)
    jaccard = compute_jaccard_similarity(node_a, node_b)
    if jaccard > 0.80:
        return True

    # 4. LLM Judge Fallback
    # Only triggered if we explicitly pass llm_func (usually when vectors are close but strings don't match rules above)
    if llm_func:
        return await llm_judge(node_a, node_b, desc_a, desc_b, llm_func)

    return False
