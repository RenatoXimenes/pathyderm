import asyncio
from pathlib import Path

import pytest

from pathyderm.generation.claims.git_audit import (
    GitAuditError,
    audit_vault_update,
    resolve_claims_vault_root,
)


def test_resolve_claims_vault_root_uses_working_dir():
    root = resolve_claims_vault_root(
        "/tmp/pathrag-workdir",
        {"claims_vault_root": "data/knowledge_vault/claims"},
    )
    assert root.endswith("/tmp/pathrag-workdir/data/knowledge_vault/claims")


def test_audit_vault_update_creates_repo_and_commit(tmp_path: Path):
    vault_root = tmp_path / "claims_vault"
    vault_root.mkdir(parents=True, exist_ok=True)
    claim_file = vault_root / "claim_1.md"
    claim_file.write_text("---\nclaim_id: 1\n---\nhello\n", encoding="utf-8")

    result = asyncio.run(
        audit_vault_update(
            str(vault_root),
            "Add initial claim",
            paths=[str(claim_file)],
        )
    )

    assert result.ok is True
    assert result.committed is True
    assert result.commit_sha
    assert claim_file.name in (result.changed_files or [])


def test_audit_vault_update_rejects_paths_outside_root(tmp_path: Path):
    vault_root = tmp_path / "claims_vault"
    vault_root.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside.md"
    outside.write_text("x", encoding="utf-8")

    with pytest.raises(GitAuditError, match="outside vault root"):
        asyncio.run(audit_vault_update(str(vault_root), "Invalid path", paths=[str(outside)]))
