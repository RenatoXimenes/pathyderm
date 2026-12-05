import asyncio
import os
import shutil
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from pathyderm.lib.utils import logger

DEFAULT_VAULT_ROOT = "data/knowledge_vault/claims"
DEFAULT_GIT_AUTHOR_NAME = "PathRAG Claims Audit"
DEFAULT_GIT_AUTHOR_EMAIL = "pathrag-claims@local"

_repo_locks: dict[str, asyncio.Lock] = {}


class GitAuditError(RuntimeError):
    pass


@dataclass
class GitAuditResult:
    ok: bool
    repo_initialized: bool = False
    committed: bool = False
    commit_sha: str | None = None
    changed_files: list[str] | None = None
    message: str = ""


def resolve_claims_vault_root(working_dir: str | None, addon_params: dict | None = None) -> str:
    addon = addon_params or {}
    configured = addon.get("claims_vault_root") or DEFAULT_VAULT_ROOT
    configured_path = Path(str(configured))
    if configured_path.is_absolute():
        return str(configured_path)

    base_dir = Path(working_dir or os.getcwd())
    return str((base_dir / configured_path).resolve())


def _get_repo_lock(vault_root: str) -> asyncio.Lock:
    key = str(Path(vault_root).resolve())
    lock = _repo_locks.get(key)
    if lock is None:
        lock = asyncio.Lock()
        _repo_locks[key] = lock
    return lock


def _sanitize_commit_message(message: str) -> str:
    cleaned = " ".join((message or "").split()).strip()
    return cleaned[:240] if cleaned else "Update claims vault"


def _normalize_paths(vault_root: str, paths: Iterable[str] | None) -> list[str]:
    if not paths:
        return []

    root = Path(vault_root).resolve()
    normalized: list[str] = []

    for raw_path in paths:
        if not raw_path:
            continue
        candidate = Path(raw_path)
        resolved = (candidate if candidate.is_absolute() else root / candidate).resolve()
        try:
            rel = resolved.relative_to(root)
        except ValueError as exc:
            raise GitAuditError(f"Path outside vault root: {raw_path}") from exc
        normalized.append(str(rel))

    return normalized


async def _run_git(
    vault_root: str, args: list[str], timeout: float = 30.0, check: bool = True
) -> str:
    if shutil.which("git") is None:
        raise GitAuditError("git CLI not available")

    proc = await asyncio.create_subprocess_exec(
        "git",
        *args,
        cwd=vault_root,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=timeout)
    except TimeoutError as exc:
        proc.kill()
        await proc.communicate()
        raise GitAuditError(f"git command timed out: git {' '.join(args)}") from exc

    out = stdout.decode("utf-8", errors="replace").strip()
    err = stderr.decode("utf-8", errors="replace").strip()

    if check and proc.returncode != 0:
        raise GitAuditError(err or out or f"git command failed: git {' '.join(args)}")

    return out or err


async def ensure_vault_repo(vault_root: str) -> GitAuditResult:
    root = Path(vault_root).resolve()
    root.mkdir(parents=True, exist_ok=True)

    git_dir = root / ".git"
    if git_dir.exists():
        return GitAuditResult(
            ok=True, repo_initialized=False, message="Repository already initialized"
        )

    await _run_git(str(root), ["init"], timeout=30.0, check=True)
    logger.info("[claims/git_audit] Initialized claims vault repo at %s", root)
    return GitAuditResult(ok=True, repo_initialized=True, message="Repository initialized")


async def audit_vault_update(
    vault_root: str,
    message: str,
    paths: Iterable[str] | None = None,
) -> GitAuditResult:
    root = str(Path(vault_root).resolve())
    relative_paths = _normalize_paths(root, paths)
    commit_message = _sanitize_commit_message(message)

    async with _get_repo_lock(root):
        init_result = await ensure_vault_repo(root)

        if relative_paths:
            await _run_git(root, ["add", "--", *relative_paths], timeout=30.0, check=True)
        else:
            await _run_git(root, ["add", "-A"], timeout=30.0, check=True)

        status_output = await _run_git(root, ["status", "--porcelain"], timeout=30.0, check=True)
        changed_files = [line[3:] for line in status_output.splitlines() if len(line) >= 4]

        if not changed_files:
            return GitAuditResult(
                ok=True,
                repo_initialized=init_result.repo_initialized,
                committed=False,
                changed_files=[],
                message="No changes to commit",
            )

        await _run_git(
            root,
            [
                "-c",
                f"user.name={DEFAULT_GIT_AUTHOR_NAME}",
                "-c",
                f"user.email={DEFAULT_GIT_AUTHOR_EMAIL}",
                "commit",
                "-m",
                commit_message,
            ],
            timeout=60.0,
            check=True,
        )
        commit_sha = await _run_git(root, ["rev-parse", "HEAD"], timeout=15.0, check=True)
        logger.info(
            "[claims/git_audit] Commit created at %s with %d files",
            root,
            len(changed_files),
        )
        return GitAuditResult(
            ok=True,
            repo_initialized=init_result.repo_initialized,
            committed=True,
            commit_sha=commit_sha,
            changed_files=changed_files,
            message=commit_message,
        )
