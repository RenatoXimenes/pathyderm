import logging
import os
from contextlib import asynccontextmanager

import uvicorn
from dotenv import load_dotenv
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
)
logger = logging.getLogger("pathrag")

# Load environment variables from .env file
# Look for .env in the current working directory or one level up from src/pathrag
env_path = os.path.join(os.getcwd(), ".env")
if not os.path.exists(env_path):
    # Fallback to project root if running from src
    env_path = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(__file__))), ".env")

if os.path.exists(env_path):
    logger.info(f"Loading environment variables from {env_path}")
    load_dotenv(env_path)
else:
    logger.warning("No .env file found. Using environment variables from the system.")

# Check for required environment variables
required_vars = ["SECRET_KEY"]
missing_vars = [var for var in required_vars if not os.getenv(var)]
if missing_vars:
    logger.warning(f"Missing required environment variables: {', '.join(missing_vars)}")
    logger.warning("Please set these variables in your .env file or environment.")
    logger.info("See .env.example for an example configuration.")

# Import models and routes
from pathyderm.api.auth.gemini_auth import router as gemini_auth_router
from pathyderm.api.auth.google_auth import router as google_auth_router
from pathyderm.api.auth.oauth import router as oauth_router
from pathyderm.api.auth.routes import router as auth_router
from pathyderm.api.features.admin.routes import router as admin_router
from pathyderm.api.features.audit.routes import router as audit_router
from pathyderm.api.features.chats.routes import router as chats_router
from pathyderm.api.features.documents.routes import router as documents_router
from pathyderm.api.features.drive.routes import router as drive_router
from pathyderm.api.features.folders.routes import router as folders_router
from pathyderm.api.features.forms.routes import router as forms_router
from pathyderm.api.features.knowledge_graph.routes import router as knowledge_graph_router
from pathyderm.api.features.prompts.routes import router as prompts_router
from pathyderm.api.features.users.routes import router as users_router
from pathyderm.api.middleware import TraceIdMiddleware

# === Pathyderm v5: new LLM audit + observability architecture ===
from pathyderm.api.routers.audit import router as llm_calls_audit_router
from pathyderm.db.session import SessionLocal, get_engine
from pathyderm.llm.audit import start_audit_worker, stop_audit_worker


@asynccontextmanager
async def lifespan(app: FastAPI):
    get_engine()  # Validate DATABASE_URL before starting background workers.

    # Clean up orphaned "processing" documents from previous server runs.
    # When uvicorn restarts (hot-reload or crash), background asyncio tasks are
    # silently killed, leaving documents permanently stuck in "processing".
    try:
        db = SessionLocal()
        try:
            from pathyderm.db.orm import Document

            orphaned = db.query(Document).filter(Document.status == "processing").all()
            if orphaned:
                logger.warning(
                    f"🧹 Found {len(orphaned)} orphaned 'processing' documents from "
                    f"previous server run. Marking as failed."
                )
                for doc in orphaned:
                    doc.status = "failed"
                    doc.error_message = (
                        "Processing stopped when the server restarted. "
                        "Select Reprocess to try again."
                    )
                db.commit()
                logger.info(f"✅ Cleaned up {len(orphaned)} orphaned documents.")
        finally:
            db.close()
    except Exception as e:
        logger.error(f"Failed to clean up orphaned documents on startup: {e}")

    # Start LLM audit worker (Pathyderm v5)
    # The worker drains the in-memory queue and persists LLM audit events.
    try:
        await start_audit_worker()
        logger.info("✅ LLM audit worker started")
    except Exception as e:
        logger.error(f"Failed to start LLM audit worker: {e}")

    yield
    # === SHUTDOWN ===
    try:
        await stop_audit_worker()
        logger.info("✅ LLM audit worker stopped (drained pending events)")
    except Exception as e:
        logger.error(f"Failed to stop LLM audit worker cleanly: {e}")


# Initialize FastAPI app
app = FastAPI(
    title="PathRAG API",
    description="API for PathRAG application with authentication, chat, document management, and knowledge graph features",
    version="1.0.0",
    lifespan=lifespan,
)

# Set the trace ID before dispatching requests so LLM calls can use it.
app.add_middleware(TraceIdMiddleware)

# Configure CORS
app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://localhost:3000",
        "http://127.0.0.1:3000",
        "http://localhost:8000",
        "http://127.0.0.1:8000",
    ],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Trace-Id"],
)

# Include routers
app.include_router(auth_router)
app.include_router(google_auth_router)
app.include_router(gemini_auth_router)
app.include_router(oauth_router)
app.include_router(drive_router)
app.include_router(users_router)
app.include_router(chats_router)
app.include_router(documents_router)
app.include_router(knowledge_graph_router)
app.include_router(admin_router)
app.include_router(folders_router, prefix="/folders", tags=["Folders"])
app.include_router(prompts_router)
app.include_router(forms_router)
app.include_router(audit_router, prefix="/api")
# The router adds /audit/llm-calls to the /api prefix.
app.include_router(llm_calls_audit_router, prefix="/api")


@app.get("/")
async def root():
    return {"message": "Welcome to PathRAG API", "docs": "/docs", "version": "1.0.0"}


if __name__ == "__main__":
    # Get configuration from environment variables
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8000"))
    reload = os.getenv("DEBUG", "False").lower() in ("true", "1", "t")

    # Log startup configuration
    logger.info(f"Starting server on {host}:{port} (reload={reload})")

    # Run the server
    uvicorn.run(
        "main:app",
        host=host,
        port=port,
        reload=reload,
        log_level=os.getenv("LOG_LEVEL", "info").lower(),
    )
