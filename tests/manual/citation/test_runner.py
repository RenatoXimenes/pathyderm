"""
Citation Test Runner — Deterministic Runner

Run each case of the golden dataset against the actual quote pipeline
PathRAG and generates detailed report per layer.

Uso:
    cd .
    python -m tests.manual.citation.test_runner
"""

import asyncio
import json
import re
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

from tests.manual.citation.golden_dataset.cases import ALL_CASES


@dataclass
class LayerResult:
    """Result of an individual layer of CiteFix."""

    layer_name: str
    passed: bool
    details: str
    corrections_made: int = 0
    time_ms: float = 0.0


@dataclass
class CaseResult:
    """Result of a complete test case."""

    case_id: str
    description: str
    passed: bool
    score: float  # 0.0 - 1.0
    layer_results: list[LayerResult] = field(default_factory=list)
    final_answer: str = ""
    expected_citations_found: int = 0
    expected_citations_total: int = 0
    abstentions_found: int = 0
    abstentions_expected: int = 0
    errors: list[str] = field(default_factory=list)
    time_ms: float = 0.0


def extract_citations_from_text(text: str) -> list[dict]:
    """Extracts all citations from the text in the format [id_doc:ID"""
    pattern = r"\[(?:id_doc:\s*)?([a-zA-Z0-9_-]+)(?:\s*[:|]\s*(?:pag:\s*)?(\d+))?(?:\s*\|\s*ln:\s*(\d+(?:-\d+)?))?\]"
    citations = []
    for match in re.finditer(pattern, text):
        citations.append(
            {
                "doc_id": match.group(1),
                "page": match.group(2),
                "lines": match.group(3),
                "raw": match.group(0),
            }
        )
    return citations


def count_abstentions(text: str) -> int:
    """Account withdrawal markings in text."""
    return len(re.findall(r"⚠️.*Afirmação sem citação verificada", text))


def count_paragraphs(text: str) -> int:
    """Account non-empty paragraphs in the text."""
    paragraphs = [p.strip() for p in text.split("\n\n") if p.strip()]
    return len(paragraphs)


def check_citation_present(text: str, expected_doc_id: str) -> bool:
    """Checks if a quote for the expected doc_id is present."""
    citations = extract_citations_from_text(text)
    return any(c["doc_id"] == expected_doc_id for c in citations)


def check_citation_has_page(text: str, doc_id: str) -> bool:
    """Check if the doc_id quote has a page."""
    citations = extract_citations_from_text(text)
    for c in citations:
        if c["doc_id"] == doc_id and c["page"]:
            return True
    return False


def check_citation_has_lines(text: str, doc_id: str) -> bool:
    """Check if the quote for doc_id has lines."""
    citations = extract_citations_from_text(text)
    for c in citations:
        if c["doc_id"] == doc_id and c["lines"]:
            return True
    return False


async def run_citefix_pipeline(answer: str, sources: list[dict]) -> tuple[str, list, dict]:
    """
    Run the actual CiteFix pipeline with the provided sources.
    Retorna (fixed_answer, corrections, metrics).
    """
    try:
        from pathyderm.generation.citation_validator import (
            validate_and_fix_citations,
        )

        fixed_answer, corrections, metrics = await validate_and_fix_citations(
            answer,
            sources,
            embedding_func=None,  # No embeddings for deterministic testing
            fast_llm_func=None,
            main_llm_func=None,
        )
        return fixed_answer, corrections, metrics
    except ImportError as e:
        raise RuntimeError(f"Não foi possível importar CiteFix: {e}")
    except Exception as e:
        raise RuntimeError(f"Erro ao executar CiteFix: {e}")


async def run_single_case(case: dict) -> CaseResult:
    """Run a single test case and return the result."""
    start_time = time.time()
    result = CaseResult(
        case_id=case["id"],
        description=case["description"],
        passed=False,
        score=0.0,
        abstentions_expected=case.get("expected_abstentions", 0),
    )

    try:
        # ── Executar CiteFix ──────────────────────────────────────
        fixed_answer, corrections, metrics = await run_citefix_pipeline(
            case["llm_answer"],
            case["sources"],
        )
        result.final_answer = fixed_answer

        # “Layer 1: Extraction of quotes “‘”—“—“—”—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—“—““—“—“—“—“—“““—“—“—“—“—“—“—“—“—“““—“—“—“—“—“—“““““—“—“—““—“—“—““—““—“—“—“—“—“—“—“—““—“—“—“—“—“—“—“—“ —““—“—“—“ —“—“—“—“—“ —“ —“—“—“—“ —“ — ”—“ — ” —“ — ” — ” — ” — “ — “ —“
        t0 = time.time()
        citations = extract_citations_from_text(fixed_answer)
        layer1 = LayerResult(
            layer_name="L1: Extração de Citações",
            passed=len(citations) > 0 or len(case["expected_citations"]) == 0,
            details=f"Encontradas {len(citations)} citações no output",
            corrections_made=len(corrections),
            time_ms=(time.time() - t0) * 1000,
        )
        result.layer_results.append(layer1)

        # “Layer 2: Validation of expected quotes “‘” – “ – – – – – – – – – – – – – – – – – – –
        t0 = time.time()
        expected = case["expected_citations"]
        found = 0
        for exp in expected:
            doc_id = exp["doc_id"]
            if check_citation_present(fixed_answer, doc_id):
                found += 1
                # Check enrichment
                if exp.get("should_have_page") and not check_citation_has_page(
                    fixed_answer, doc_id
                ):
                    result.errors.append(f"Citação {doc_id} deveria ter página mas não tem")
                if exp.get("should_have_lines") and not check_citation_has_lines(
                    fixed_answer, doc_id
                ):
                    result.errors.append(f"Citação {doc_id} deveria ter linhas mas não tem")
            elif exp.get("should_be_inserted"):
                # Quotation should be inserted by CiteFix
                result.errors.append(f"Citação {doc_id} deveria ter sido inserida mas não foi")
            elif exp.get("should_be_corrected"):
                # Quotation should be corrected
                original_id = exp.get("original_id")
                if original_id and original_id not in fixed_answer:
                    found += 1  # Corrected = original removed and replaced
                else:
                    result.errors.append(f"Citação alucinada {original_id} não foi corrigida")

        result.expected_citations_found = found
        result.expected_citations_total = len(expected)
        layer2 = LayerResult(
            layer_name="L2: Validação de Citações Esperadas",
            passed=found == len(expected),
            details=f"Encontradas {found}/{len(expected)} citações esperadas",
            time_ms=(time.time() - t0) * 1000,
        )
        result.layer_results.append(layer2)

        # ── Layer 3: Abstention ───────────────────────────────────
        t0 = time.time()
        abstentions = count_abstentions(fixed_answer)
        result.abstentions_found = abstentions
        expected_abst = case.get("expected_abstentions", 0)
        layer3 = LayerResult(
            layer_name="L3: Abstention",
            passed=abstentions == expected_abst,
            details=f"Abstentions: {abstentions} encontradas, {expected_abst} esperadas",
            time_ms=(time.time() - t0) * 1000,
        )
        result.layer_results.append(layer3)

        # ── Layer 4: Coverage Metrics ─────────────────────────────
        t0 = time.time()
        recall = metrics.get("recall", 0.0)
        uncited = metrics.get("uncited_paragraphs", 0)
        total_paras = count_paragraphs(fixed_answer)
        layer4 = LayerResult(
            layer_name="L4: Coverage Metrics",
            passed=recall >= 0.7 or (expected_abst > 0 and abstentions == expected_abst),
            details=f"Recall: {recall:.2f}, Uncited: {uncited}, Total paragraphs: {total_paras}",
            time_ms=(time.time() - t0) * 1000,
        )
        result.layer_results.append(layer4)

        # ── Layer 5: Formato Normalizado ──────────────────────────
        t0 = time.time()
        format_issues = []
        for c in citations:
            if not c["doc_id"].startswith("doc_"):
                format_issues.append(f"ID não padronizado: {c['doc_id']}")
        layer5 = LayerResult(
            layer_name="L5: Formato Normalizado",
            passed=len(format_issues) == 0,
            details="Formato OK" if not format_issues else f"Issues: {', '.join(format_issues)}",
            time_ms=(time.time() - t0) * 1000,
        )
        result.layer_results.append(layer5)

        # ── Score Final ───────────────────────────────────────────
        layers_passed = sum(1 for lr in result.layer_results if lr.passed)
        total_layers = len(result.layer_results)
        citation_score = found / len(expected) if expected else 1.0
        abstention_score = 1.0 if abstentions == expected_abst else 0.5
        result.score = (
            0.4 * citation_score
            + 0.2 * abstention_score
            + 0.2 * (layers_passed / total_layers)
            + 0.2 * min(recall, 1.0)
        )
        result.passed = result.score >= 0.8 and len(result.errors) == 0

    except Exception as e:
        result.errors.append(f"Erro fatal: {e!s}")
        result.score = 0.0

    result.time_ms = (time.time() - start_time) * 1000
    return result


def print_report(results: list[CaseResult]):
    """Prints a formatted report."""
    print("\n" + "=" * 80)
    print("RELATÓRIO DE TESTES — PIPELINE DE CITAÇÕES")
    print("=" * 80)

    total = len(results)
    passed = sum(1 for r in results if r.passed)
    failed = total - passed
    avg_score = sum(r.score for r in results) / total if total else 0

    print(f"\nResumo: {passed}/{total} passaram | {failed} falharam | Score médio: {avg_score:.2f}")
    print("-" * 80)

    for r in results:
        status = "✅ PASS" if r.passed else "❌ FAIL"
        print(f"\n{status} [{r.case_id}] ({r.time_ms:.0f}ms)")
        print(f"  Descrição: {r.description}")
        print(f"  Score: {r.score:.2f}")
        print(f"  Citações: {r.expected_citations_found}/{r.expected_citations_total} encontradas")
        print(
            f"  Abstentions: {r.abstentions_found} encontradas, {r.abstentions_expected} esperadas"
        )

        for lr in r.layer_results:
            layer_status = "✅" if lr.passed else "❌"
            print(f"    {layer_status} {lr.layer_name}: {lr.details} ({lr.time_ms:.1f}ms)")

        if r.errors:
            print("  ⚠️  Erros:")
            for err in r.errors:
                print(f"    - {err}")

        if not r.passed:
            print("  📝 Output final (primeiros 300 chars):")
            preview = r.final_answer[:300].replace("\n", "\n    ")
            print(f"    {preview}...")

    print("\n" + "=" * 80)
    print("FIM DO RELATÓRIO")
    print("=" * 80 + "\n")


async def main():
    """Executes all cases and generates a report."""
    print(f"\nExecutando {len(ALL_CASES)} casos de teste...\n")

    results = []
    for case in ALL_CASES:
        print(f"  Executando: {case['id']} — {case['description'][:60]}...")
        result = await run_single_case(case)
        results.append(result)

    print_report(results)

    # Write JSON report for programmatic analysis
    report_path = Path("reports/citation.json")
    report_path.parent.mkdir(exist_ok=True)
    report_data = {
        "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
        "total_cases": len(results),
        "passed": sum(1 for r in results if r.passed),
        "failed": sum(1 for r in results if not r.passed),
        "avg_score": sum(r.score for r in results) / len(results) if results else 0,
        "cases": [
            {
                "id": r.case_id,
                "passed": r.passed,
                "score": r.score,
                "time_ms": r.time_ms,
                "citations_found": r.expected_citations_found,
                "citations_total": r.expected_citations_total,
                "abstentions_found": r.abstentions_found,
                "abstentions_expected": r.abstentions_expected,
                "layers": [
                    {
                        "name": lr.layer_name,
                        "passed": lr.passed,
                        "details": lr.details,
                        "time_ms": lr.time_ms,
                    }
                    for lr in r.layer_results
                ],
                "errors": r.errors,
                "final_answer": r.final_answer,
            }
            for r in results
        ],
    }
    with open(report_path, "w") as f:
        json.dump(report_data, f, indent=2, ensure_ascii=False)
    print(f"Relatório JSON salvo em: {report_path}")

    return all(r.passed for r in results)


if __name__ == "__main__":
    success = asyncio.run(main())
    sys.exit(0 if success else 1)
