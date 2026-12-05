import os
import sys

sys.path.append(os.path.join(os.path.dirname(__file__), "../../src"))

from pathyderm.lib.prompts import PROMPTS
from pathyderm.lib.utils import encode_string_by_tiktoken

language = "Portuguese"
entity_types_names = ["organization", "person", "geo", "event", "law", "role", "date"]
entity_definitions_str = "Nenhuma definição adicional."
examples = "\n".join(PROMPTS["entity_extraction_examples"]).format(
    tuple_delimiter=PROMPTS["DEFAULT_TUPLE_DELIMITER"],
    record_delimiter=PROMPTS["DEFAULT_RECORD_DELIMITER"],
    completion_delimiter=PROMPTS["DEFAULT_COMPLETION_DELIMITER"],
    entity_types=",".join(entity_types_names),
    language=language,
)
extraction_instructions = "Nenhuma instrução adicional."

context_base = dict(
    tuple_delimiter=PROMPTS["DEFAULT_TUPLE_DELIMITER"],
    record_delimiter=PROMPTS["DEFAULT_RECORD_DELIMITER"],
    completion_delimiter=PROMPTS["DEFAULT_COMPLETION_DELIMITER"],
    entity_types=",".join(entity_types_names),
    entity_definitions=entity_definitions_str,
    examples=examples,
    language=language,
    extraction_instructions=extraction_instructions,
)

prompt = PROMPTS["entity_extraction"]

# simulate a chunk with overlap
current_context = context_base.copy()
# 600 chars overlap ~ 150 tokens + 1200 tokens chunk
current_context["input_text"] = (
    "[Contexto anterior]: " + "a" * 600 + "\n\n---TEXTO ATUAL---\n" + "token " * 1200
)
hint_prompt = prompt.format(**current_context)

tokens = len(encode_string_by_tiktoken(hint_prompt))
base_tokens = len(encode_string_by_tiktoken(prompt.format(**{**context_base, "input_text": ""})))

print(f"Base Prompt (Instructions + Examples) Tokens: {base_tokens}")
print(f"Total Tokens with 1200-token chunk + 600 char overlap: {tokens}")
