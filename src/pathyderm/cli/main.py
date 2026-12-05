"""
Pathyderm CLI — entrypoint principal.

Use (after `pip install -e .`):
    pathyderm --help
    pathyderm api start
    pathyderm db upgrade
"""

from __future__ import annotations

import sys


def _try_typer():
    """Lazy import of typer (not mandatory if only the module is imported)."""
    try:
        import typer

        return typer
    except ImportError:
        print(
            "ERRO: typer não instalado. Rode `make dev` ou `uv add typer`.",
            file=sys.stderr,
        )
        sys.exit(1)


typer = _try_typer()
app = typer.Typer(help="Pathyderm CLI", no_args_is_help=True)

# ----------------------------------------------------------------------------
# Sub-apps
# ----------------------------------------------------------------------------
api_app = typer.Typer(help="API server")
db_app = typer.Typer(help="Database / Alembic")
audit_app = typer.Typer(help="LLM audit (consultas)")

app.add_typer(api_app, name="api")
app.add_typer(db_app, name="db")
app.add_typer(audit_app, name="audit")


# ----------------------------------------------------------------------------
# api
# ----------------------------------------------------------------------------
@api_app.command("start")
def api_start(
    host: str = typer.Option("0.0.0.0", help="Host"),
    port: int = typer.Option(8000, help="Port"),
    reload: bool = typer.Option(True, help="Auto-reload em dev"),
) -> None:
    """Starts the FastAPI server."""
    import uvicorn

    uvicorn.run("pathyderm.main:app", host=host, port=port, reload=reload)


# ----------------------------------------------------------------------------
# db
# ----------------------------------------------------------------------------
_ALEMBIC_INI = "db/alembic.ini"


@db_app.command("upgrade")
def db_upgrade(revision: str = typer.Argument("head")) -> None:
    """alembic -c db/alembic.ini upgrade <revision>"""
    import subprocess

    subprocess.run(["alembic", "-c", _ALEMBIC_INI, "upgrade", revision], check=True)


@db_app.command("downgrade")
def db_downgrade(revision: str = typer.Argument("-1")) -> None:
    """alembic -c db/alembic.ini downgrade <revision>"""
    import subprocess

    subprocess.run(["alembic", "-c", _ALEMBIC_INI, "downgrade", revision], check=True)


@db_app.command("revision")
def db_revision(
    msg: str = typer.Option(..., "-m", "--message", help="Descrição"),
    autogenerate: bool = typer.Option(True, "--autogenerate/--manual"),
) -> None:
    """alembic -c db/alembic.ini revision --autogenerate -m <msg>"""
    import subprocess

    cmd = ["alembic", "-c", _ALEMBIC_INI, "revision", "-m", msg]
    if autogenerate:
        cmd.append("--autogenerate")
    subprocess.run(cmd, check=True)


@db_app.command("status")
def db_status() -> None:
    """Shows migration history."""
    import subprocess

    subprocess.run(["alembic", "-c", _ALEMBIC_INI, "history"], check=True)
    subprocess.run(["alembic", "-c", _ALEMBIC_INI, "current"], check=True)


# ----------------------------------------------------------------------------
# audit
# ----------------------------------------------------------------------------
@audit_app.command("recent")
def audit_recent(
    limit: int = typer.Option(20, help="Quantidade"),
    role: str | None = typer.Option(None, help="Filtra por role"),
    status: str | None = typer.Option(None, help="ok|partial|error|cancelled"),
) -> None:
    """Lists the latest audited LLM calls."""
    from sqlalchemy import select

    from pathyderm.db.models import LLMAuditEventModel
    from pathyderm.db.session import get_session

    with get_session() as session:
        query = (
            select(LLMAuditEventModel).order_by(LLMAuditEventModel.created_at.desc()).limit(limit)
        )
        if role:
            query = query.where(LLMAuditEventModel.role == role)
        if status:
            query = query.where(LLMAuditEventModel.status == status)
        rows = session.execute(query).scalars().all()

    for row in rows:
        cost = f"${row.cost_usd:.6f}" if row.cost_usd else "?"
        print(
            f"{row.created_at} {row.status:8} {row.role:24} "
            f"{row.provider}:{row.model:30} {row.latency_ms:>6}ms "
            f"in={row.input_tokens or 0:>5} out={row.output_tokens or 0:>5} {cost}"
        )


def main() -> None:
    """Console-script entrypoint (defined in pyproject.toml)."""
    app()


if __name__ == "__main__":
    main()
