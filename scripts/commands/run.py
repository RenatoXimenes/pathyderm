import os
import sys

import uvicorn
from dotenv import load_dotenv

# scripts/commands/run.py — up FastAPI dev server. Repo root is 2 levels
# above. Add repo_root/src to sys.path to import patyderm.
_REPO_ROOT = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))
sys.path.append(os.path.join(_REPO_ROOT, "src"))
os.chdir(_REPO_ROOT)  # uvicorn.run reload_dirs needs correct cwd

if __name__ == "__main__":
    load_dotenv()
    # Get configuration from environment variables
    host = os.getenv("API_HOST", os.getenv("HOST", "0.0.0.0"))
    port = int(os.getenv("API_PORT", os.getenv("PORT", "8000")))
    reload = os.getenv("PATHYDERM_DEBUG", os.getenv("DEBUG", "False")).lower() in ("true", "1", "t")

    # Run the server
    reload_excludes = [
        "logs/*",
        "data/*",
        ".venv/*",
        "node_modules/*",
        ".git/*",
        "vendor/*",
        "scripts/*",
        "uploads/*",
        "**/cli/*",
        "*.log",
        "*.pyc",
        "__pycache__/*",
    ]

    uvicorn.run(
        "pathyderm.main:app",
        host=host,
        port=port,
        reload=reload,
        reload_dirs=["src", "."] if reload else None,
        reload_includes=["*.py"] if reload else None,
        reload_excludes=reload_excludes if reload else None,
        log_level=os.getenv("LOG_LEVEL", "info").lower(),
    )
