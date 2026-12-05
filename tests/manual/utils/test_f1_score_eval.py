import os
import sys

sys.path.append(os.path.join(os.getcwd(), "src"))
from pathyderm.generation.citation_validator import validate_and_fix_citations

mock_sources = [
    {
        "id": 0,
        "content": "[ln:10] Acme Health Institute signed a contract with Globex for [ln:11] software supply worth 10 million. [ln:12] In case of unjustified termination, the penalty will be 5%.",
        "page_number": 1,
    },
    {
        "id": 1,
        "content": "[ln:5] The witness confirmed in court that John Example [ln:6] did not receive PPE and worked exposed to unhealthy agents.",
        "page_number": 2,
    },
]

test_cases = [
    {
        "name": "Correct Citation",
        "content": "The penalty for termination would be 5% under Acme Health Institute guidelines [id_doc:0|pag:1|ln:12].",
    },
    {
        "name": "Missing Citation Triggering Coverage Check",
        "content": "The witness confirmed that John Example did not receive PPE when entering the factory.",
    },
]

print("=== STARTING CITEFIX & METRICS VALIDATION ===\\n")

for i, test in enumerate(test_cases):
    print(f"Test {i + 1}: {test['name']}")
    fixed_text, corrections, metrics = validate_and_fix_citations(test["content"], mock_sources)
    print(f"Fixed Text   : {fixed_text}")
    print(f"Coverage     : Recall={metrics['recall']}, Uncited={metrics['uncited_paragraphs']}")
    print("-" * 50)
