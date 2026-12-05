"""Regression tests for inject_line_numbers — leading page-marker handling.

Background: chunking.py:442 prepends a `<!-- Page N -->\\n` marker to the
chunk's `final_content` before storing in the DB. The marker is purely a
reference signal for the LLM and does NOT correspond to a line in the
canonical `extracted_text`. Without special handling, `inject_line_numbers`
would consume `[ln:start_line]` on the injected marker, shifting every
subsequent line by +1 relative to the document frame the UI uses for
highlights.

Empirically measured drift across 245 historical citations:
  - 86.5% had delta=+1 between chunk-runtime and extracted_text frames
  - The fix below brings the strongly-aligned ratio from 0.4% to 37.1%
    (limited by other ingestion issues — e.g. final_content.strip() —
    that are out of scope for this single fix).
"""

from pathyderm.lib.utils import inject_line_numbers


def test_leading_page_marker_does_not_consume_a_line_number():
    """`<!-- Page N -->\\n` at the very start of the chunk content is the
    injected marker. The first real chunk line must still be `[ln:start_line]`,
    not `[ln:start_line+1]`."""
    content = "<!-- Page 1 -->\n## I) SÍNTESE DA AÇÃO\n\nA Solicitante narra que foi admitida..."
    result = inject_line_numbers(content, start_line=14, filename="test.pdf")
    lines = result.split("\n")
    # marker preserved as a header (no line tag)
    assert lines[0] == "<!-- Page 1 -->"
    # next content line gets start_line, NOT start_line+1
    assert lines[1] == "[ln:14] ## I) SÍNTESE DA AÇÃO"
    # the narrative line that follows aligns with start_line+2 (one blank between)
    assert any("[ln:16] A Solicitante narra" in ln for ln in lines), result


def test_no_leading_marker_unchanged():
    """When there's no leading page marker, behavior matches the legacy."""
    content = "## Pure content\nFirst sentence.\n\nSecond sentence."
    result = inject_line_numbers(content, start_line=5, filename="test.pdf")
    lines = result.split("\n")
    assert lines[0] == "[ln:5] ## Pure content"
    assert lines[1] == "[ln:6] First sentence."
    assert any("[ln:8] Second sentence." in ln for ln in lines), result


def test_inner_page_markers_are_still_numbered():
    """Only the leading marker is treated as injected — page markers that
    appear inside the chunk body (real document content) must still receive
    line numbers as before."""
    content = "<!-- Page 1 -->\nFirst chunk content.\n<!-- Page 2 -->\nSecond page content."
    result = inject_line_numbers(content, start_line=10, filename="test.pdf")
    # leading marker = no [ln:]
    assert result.startswith("<!-- Page 1 -->\n")
    # First content line gets [ln:10]
    assert "[ln:10] First chunk content." in result
    # Inner Page 2 marker still gets numbered (it represents a real boundary)
    assert "[ln:11] <!-- Page 2 -->" in result
    assert "[ln:12] Second page content." in result


def test_none_start_line_returns_content_unchanged():
    """Sanity: None start_line short-circuits as before."""
    content = "<!-- Page 1 -->\nsomething"
    assert inject_line_numbers(content, None) == content
