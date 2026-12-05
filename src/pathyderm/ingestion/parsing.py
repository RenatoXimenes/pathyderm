import re
import unicodedata

from pathyderm.lib.prompts import GRAPH_FIELD_SEP, PROMPTS
from pathyderm.lib.utils import split_string_by_multi_markers

FORBIDDEN_TOKENS = [
    PROMPTS["DEFAULT_TUPLE_DELIMITER"],
    PROMPTS["DEFAULT_RECORD_DELIMITER"],
    PROMPTS["DEFAULT_COMPLETION_DELIMITER"],
    GRAPH_FIELD_SEP,
]
DATE_RE = re.compile(r"^\d{1,2}/\d{1,2}/\d{2,4}$")
TIME_RE = re.compile(r"^\d{1,2}:\d{2}(:\d{2})?$")
DOC_ID_RE = re.compile(r"^(ID[ ._-]*\w+|DOCUMENTO\s+\d+|N[ÚU]MERO DO DOCUMENTO\s+\d+)$")
LONG_NUMBER_RE = re.compile(r"^\d{6,}$")
ALNUM_CODE_RE = re.compile(r"^(?=.*\d)[A-Z0-9]{6,}$")
EMAIL_RE = re.compile(r"\b[A-Z0-9._%+-]+@[A-Z0-9.-]+\.[A-Z]{2,}\b", re.IGNORECASE)
URL_RE = re.compile(r"^https?://", re.IGNORECASE)
CURRENCY_RE = re.compile(
    r"^[R$€£¥US]*\$?\s*[\d.,]+\s*"
    r"(MIL(H[ÕO]ES|HOE)?|BILH[ÕO]ES|TRILH[ÕO]ES|MILH[ÃA]O|BILH[ÃA]O)?$",
    re.IGNORECASE,
)
HEX_CODE_RE = re.compile(r"^[A-F0-9]{6,}$", re.IGNORECASE)
ID_TRAILING_RE = re.compile(r"\bID\s+[A-Z0-9]{4,}$")
DATE_TEXT_RE = re.compile(
    r"^DATA\s+\d{1,2}\s+DE\s+(JANEIRO|FEVEREIRO|MARCO|MARÇO|ABRIL|MAIO|JUNHO|JULHO|AGOSTO|SETEMBRO|OUTUBRO|NOVEMBRO|DEZEMBRO)\s+DE\s+\d{4}$"
)
DATE_TEXT_SHORT_RE = re.compile(
    r"^\d{1,2}\s+DE\s+(JANEIRO|FEVEREIRO|MARCO|MARÇO|ABRIL|MAIO|JUNHO|JULHO|AGOSTO|SETEMBRO|OUTUBRO|NOVEMBRO|DEZEMBRO)\s+DE\s+\d{4}$"
)
# Monetary values: R$ 600,00 / R$ 30.000,00 etc.
MONETARY_RE = re.compile(
    r"^R\$\s*[\d.,]+$",
    re.IGNORECASE,
)
# Process numbers with a document label and structured numeric identifier.
PROCESS_NUMBER_RE = re.compile(
    r"^((PROCESSO|DOCUMENT|FILE|CASE)\s+)?(N[ºO°]|NO\.?|#)?\s*\d{5,}-[\d.]+$",
    re.IGNORECASE,
)
# CBO codes: CBO 322205
CBO_RE = re.compile(r"^CBO\s*\d{4,}$", re.IGNORECASE)
# Bank account / agency patterns
BANK_ACCOUNT_RE = re.compile(r"^(CONTA|AG[ÊE]NCIA):?\s*[\d.-]+$", re.IGNORECASE)
# Generic financial labels
GENERIC_FINANCIAL_RE = re.compile(
    r"^(VALOR TOTAL|L[ÍI]QUIDO A PAGAR|TOTAL DE PROVENTOS|VALOR TOTAL PROVENTOS|TOTAL DESCONTOS)$",
    re.IGNORECASE,
)
GENERIC_ENTITY_NAMES = {
    "ASSINADO ELETRONICAMENTE",
    "DOCUMENTO ASSINADO ELETRONICAMENTE",
    "SIGNED ELECTRONICALLY",
    "PARTE",
    "PARTY",
    "RESPONSAVEL",
    "RESPONSÁVEL",
    "RESPONSIBLE",
    "AUTOR",
    "AUTHOR",
    "ESPECIALISTA",
    "EXPERT",
    "INSPETOR",
    "INSPECTOR",
    "PACIENTES",
    "PATIENTS",
    "TESTEMUNHA",
    "WITNESS",
}


def _sanitize_llm_text(value: str) -> str:
    if value is None:
        return ""
    text = value
    for token in FORBIDDEN_TOKENS:
        if token:
            text = text.replace(token, " ")
    text = text.replace("\n", " ").replace("\r", " ")

    # Clean up hallucinated tuple delimiters with confidence scores (e.g. "DESC"|>0.9)
    # The regex matches an optional quote ", then </|>, <|>, |>, or <|,
    # followed by optional spaces and optional float numbers.
    text = re.sub(r'"?(?:</\|>|<\|>|\|>|<\|)\s*\d*(?:\.\d+)?', " ", text)

    # Remove rogue trailing quotes that got orphaned if split failed previously
    text = re.sub(r"\"$", "", text.strip())

    return " ".join(text.split())


def _is_noise_entity_name(entity_name: str, entity_type: str | None = None) -> bool:
    if not entity_name:
        return True
    if URL_RE.match(entity_name):
        return True
    if DATE_RE.match(entity_name) or TIME_RE.match(entity_name):
        return True
    if DOC_ID_RE.match(entity_name):
        return True
    if DATE_TEXT_RE.match(entity_name):
        return True
    if DATE_TEXT_SHORT_RE.match(entity_name):
        return True
    if LONG_NUMBER_RE.match(entity_name):
        return True
    if entity_type in {
        "OUTROS",
        "DOCUMENTO_PROCESSUAL",
        "CONCEITO_TECNICO",
    } and ALNUM_CODE_RE.match(entity_name):
        return True
    if EMAIL_RE.search(entity_name):
        return True
    if CURRENCY_RE.match(entity_name):
        return True
    if HEX_CODE_RE.match(entity_name):
        return True
    if entity_name in GENERIC_ENTITY_NAMES:
        return True
    if entity_name.startswith("ID ") or entity_name.startswith("ID."):
        return True
    if ID_TRAILING_RE.search(entity_name):
        return True
    if " ID " in entity_name and entity_type in {"OUTROS", "DOCUMENTO_PROCESSUAL"}:
        return True
    if entity_name.startswith("ASSINADO ELETRONICAMENTE"):
        return True
    if entity_name.startswith("NÚMERO DO DOCUMENTO") or entity_name.startswith(
        "NUMERO DO DOCUMENTO"
    ):
        return True
    if entity_name.startswith("DOCUMENTO ") and re.search(r"\d", entity_name):
        return True
    if entity_name.startswith("E-MAIL"):
        return True
    # Monetary values (R$ 600,00)
    if MONETARY_RE.match(entity_name):
        return True
    # Process numbers with a document label and structured numeric identifier.
    if PROCESS_NUMBER_RE.match(entity_name):
        return True
    # CBO codes (CBO 322205)
    if CBO_RE.match(entity_name):
        return True
    # Bank account / agency
    if BANK_ACCOUNT_RE.match(entity_name):
        return True
    # Generic financial labels
    if GENERIC_FINANCIAL_RE.match(entity_name):
        return True
    return False


def _normalize_entity_name(entity_name: str) -> str:
    normalized = " ".join(entity_name.split())
    for prefix in ["EGRÉGIO ", "EGREGIO ", "HONORABLE ", "HONOURABLE "]:
        if normalized.startswith(prefix):
            normalized = normalized.replace(prefix, "", 1)

    suffixes = [
        " S.A.",
        " S/A",
        " S.A",
        " LTDA.",
        " LTDA",
        " INC.",
        " INC",
        " LLC",
        " CORP.",
        " CORP",
        " CO.",
        " CO",
    ]
    for suffix in suffixes:
        if normalized.endswith(suffix):
            normalized = normalized[: -len(suffix)].strip()

    normalized = normalized.replace("ARTIGO ", "ART. ")

    return normalized


def _infer_entity_type(entity_name: str, current_type: str) -> str:
    name = entity_name
    if any(
        suffix in name
        for suffix in [" LTDA", " LTD", " LLC", " INC", " S.A", " S/A", " CORP", " CO."]
    ):
        return "ORGANIZACAO"
    # Legal documents and norms → DOCUMENTO
    if name.startswith("MANUAL ") or name.startswith("RELATÓRIO ") or name.startswith("RELATORIO "):
        return "DOCUMENTO"
    if name.startswith("POLÍTICA ") or name.startswith("POLITICA ") or name.startswith("GUIA "):
        return "DOCUMENTO"
    # Law articles, decrees, resolutions
    if re.match(r"^(ART\.?|ARTIGO)\s+\d", name):
        return "DOCUMENTO"
    if re.match(r"^LEI\s+[\dN]", name):
        return "DOCUMENTO"
    if re.match(r"^(S[ÚU]MULA|DECRETO|PORTARIA|RESOLU[CÇ][ÃA]O|NORMA)\s+", name):
        return "DOCUMENTO"
    # Geographic suffixes
    if name.endswith("/DF") or name.endswith("/SP") or name.endswith("/RJ"):
        return "LOCALIZACAO"
    return current_type


def _normalize_keywords(value: str) -> list[str]:
    raw_parts = split_string_by_multi_markers(value, [GRAPH_FIELD_SEP, ",", ";"])
    normalized = []
    for kw in raw_parts:
        kw_upper = kw.upper()
        # Remove accents
        kw_upper = "".join(
            c for c in unicodedata.normalize("NFD", kw_upper) if unicodedata.category(c) != "Mn"
        )
        norm_kw = re.sub(r"[^\w]+", "_", kw_upper).strip("_")
        if len(norm_kw) < 3:
            continue
        normalized.append(norm_kw)
    return list(dict.fromkeys(normalized))
