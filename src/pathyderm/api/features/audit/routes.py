import json
import logging
from typing import Any

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func
from sqlalchemy.orm import Session

from pathyderm.api.auth.jwt_handler import get_current_user
from pathyderm.db.orm import Folder, Thread, TokenLog, UserSettings, get_db

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/audit", tags=["Audit"])
from pathyderm.llm.model_pricing import (  # noqa: E402 - kept in original load order
    BASE_PRICING,
    get_model_cost_rates,
)


class PricingUpdate(BaseModel):
    models_pricing: dict[str, dict[str, float]]


@router.get("/usage")
def get_audit_usage(
    db: Session = Depends(get_db),
):  # Ignore auth for simple internal dashboard or just use get_current_user if strict
    """
    Returns aggregated token usage per folder and per thread
    """

    # 1. General Stats
    total_cost = db.query(func.sum(TokenLog.cost_usd)).scalar() or 0.0
    total_tokens = db.query(func.sum(TokenLog.total_tokens)).scalar() or 0

    extraction_tokens = (
        db.query(func.sum(TokenLog.total_tokens)).filter(TokenLog.action == "extraction").scalar()
        or 0
    )
    chat_tokens = (
        db.query(func.sum(TokenLog.total_tokens)).filter(TokenLog.action == "chat").scalar() or 0
    )

    from sqlalchemy import case

    # 2. Group by Folder
    folders_usage = (
        db.query(
            Folder.name,
            Folder.id,
            func.sum(TokenLog.total_tokens).label("total_tokens"),
            func.sum(TokenLog.cost_usd).label("cost_usd"),
            func.array_agg(
                func.distinct(case((TokenLog.action == "embedding", TokenLog.model), else_=None))
            ).label("embedding_models"),
            func.array_agg(
                func.distinct(case((TokenLog.action == "extraction", TokenLog.model), else_=None))
            ).label("extraction_models"),
            func.sum(case((TokenLog.action == "embedding", TokenLog.total_tokens), else_=0)).label(
                "embedding_tokens"
            ),
            func.sum(case((TokenLog.action == "extraction", TokenLog.total_tokens), else_=0)).label(
                "extraction_tokens"
            ),
            func.sum(
                case((TokenLog.action == "extraction", TokenLog.prompt_tokens), else_=0)
            ).label("extraction_prompt_tokens"),
            func.sum(
                case((TokenLog.action == "extraction", TokenLog.completion_tokens), else_=0)
            ).label("extraction_completion_tokens"),
            func.sum(case((TokenLog.action == "embedding", TokenLog.cost_usd), else_=0)).label(
                "embedding_cost"
            ),
            func.sum(case((TokenLog.action == "extraction", TokenLog.cost_usd), else_=0)).label(
                "extraction_cost"
            ),
        )
        .join(TokenLog, Folder.id == TokenLog.folder_id)
        .filter(TokenLog.action.in_(["embedding", "extraction"]))
        .group_by(Folder.id, Folder.name)
        .all()
    )

    folders_data = [
        {
            "folder_id": str(f.id),
            "name": f.name,
            "embedding_models": [m for m in f.embedding_models if m] if f.embedding_models else [],
            "extraction_models": [m for m in f.extraction_models if m]
            if f.extraction_models
            else [],
            "total_tokens": f.total_tokens or 0,
            "cost_usd": float(f.cost_usd or 0.0),
            "embedding_tokens": f.embedding_tokens or 0,
            "extraction_tokens": f.extraction_tokens or 0,
            "extraction_prompt_tokens": f.extraction_prompt_tokens or 0,
            "extraction_completion_tokens": f.extraction_completion_tokens or 0,
            "embedding_cost": float(f.embedding_cost or 0.0),
            "extraction_cost": float(f.extraction_cost or 0.0),
        }
        for f in folders_usage
    ]

    # 3. Group by Chat/Thread
    threads_usage = (
        db.query(
            Thread.title,
            Thread.uuid,
            func.sum(TokenLog.total_tokens).label("total_tokens"),
            func.sum(TokenLog.prompt_tokens).label("prompt_tokens"),
            func.sum(TokenLog.completion_tokens).label("completion_tokens"),
            func.sum(TokenLog.cost_usd).label("cost_usd"),
            func.array_agg(func.distinct(TokenLog.model)).label("models_used"),
        )
        .join(TokenLog, Thread.uuid == TokenLog.thread_uuid)
        .group_by(Thread.uuid, Thread.title)
        .all()
    )

    threads_data = [
        {
            "thread_uuid": t.uuid,
            "title": t.title or "Untitled Chat",
            "models_used": t.models_used if t.models_used else [],
            "total_tokens": t.total_tokens or 0,
            "prompt_tokens": t.prompt_tokens or 0,
            "completion_tokens": t.completion_tokens or 0,
            "cost_usd": float(t.cost_usd or 0.0),
        }
        for t in threads_usage
    ]

    return {
        "summary": {
            "total_cost_usd": float(total_cost),
            "total_tokens": total_tokens,
            "extraction_tokens": extraction_tokens,
            "chat_tokens": chat_tokens,
        },
        "by_folder": folders_data,
        "by_thread": threads_data,
    }


@router.get("/quote")
async def get_usd_quote():
    """
    Fetches the current BRL/USD quote from a free public API
    """
    try:
        async with httpx.AsyncClient() as client:
            resp = await client.get("https://economia.awesomeapi.com.br/last/USD-BRL")
            data = resp.json()
            bid_str = data.get("USDBRL", {}).get("bid", "5.50")
            return {"usd_to_brl": float(bid_str)}
    except Exception as e:
        logger.error(f"Failed to fetch USD quote: {e}")
        return {"usd_to_brl": 5.50}


@router.get("/pricing")
def get_pricing(db: Session = Depends(get_db)):
    base_pricing = BASE_PRICING.copy()

    settings = db.query(UserSettings).first()
    if settings and settings.models_pricing:
        try:
            saved_pricing = json.loads(settings.models_pricing)
            # Merge saving priority to user configured
            for k, v in saved_pricing.items():
                base_pricing[k] = v
            return base_pricing
        except Exception:
            pass
    return base_pricing


def trigger_cost_recalculation(pricing_dict: dict[str, Any]):
    from pathyderm.db.orm import SessionLocal

    db = SessionLocal()
    try:
        # We need the full merged pricing configuration to properly recalculate
        full_pricing = BASE_PRICING.copy()
        full_pricing.update(pricing_dict)

        models = db.query(TokenLog.model).distinct().all()
        for (model_name,) in models:
            input_cost, output_cost = get_model_cost_rates(model_name, full_pricing)

            db.query(TokenLog).filter(TokenLog.model == model_name).update(
                {
                    TokenLog.cost_usd: (TokenLog.prompt_tokens * input_cost / 1_000_000)
                    + (TokenLog.completion_tokens * output_cost / 1_000_000)
                },
                synchronize_session=False,
            )

        db.commit()
        logger.info("Successfully recalculated all token costs based on new pricing.")
    except Exception as e:
        logger.error(f"Error recalculating costs: {e}")
        db.rollback()
    finally:
        db.close()


@router.post("/pricing")
def update_pricing(
    data: PricingUpdate,
    background_tasks: BackgroundTasks,
    db: Session = Depends(get_db),
    current_user=Depends(get_current_user),
):
    settings = db.query(UserSettings).first()
    if not settings:
        settings = UserSettings(user_id=current_user.id)
        db.add(settings)

    settings.models_pricing = json.dumps(data.models_pricing)
    db.commit()

    background_tasks.add_task(trigger_cost_recalculation, data.models_pricing)
    return {"status": "success"}


class DeleteLogsRequest(BaseModel):
    folder_id: str | None = None
    thread_uuid: str | None = None
    delete_all: bool | None = False
    type_filter: str | None = None


@router.delete("/logs")
def delete_audit_logs(req: DeleteLogsRequest, db: Session = Depends(get_db)):
    try:
        query = db.query(TokenLog)
        target = ""
        if req.delete_all:
            if req.type_filter == "folders":
                query = query.filter(TokenLog.action.in_(["embedding", "extraction"]))
                target = "All logs (folders)"
            elif req.type_filter == "chats":
                query = query.filter(TokenLog.action == "chat")
                target = "All logs (chats)"
            else:
                target = "All logs"
            query.delete()
        elif req.folder_id:
            query = query.filter(TokenLog.folder_id == int(req.folder_id))
            query.delete()
            target = "Folder logs"
        elif req.thread_uuid:
            query = query.filter(TokenLog.thread_uuid == req.thread_uuid)
            query.delete()
            target = "Conversation logs"
        else:
            return {"status": "error", "message": "Insufficient parameters for deletion."}

        db.commit()
        return {"status": "success", "message": f"{target} deleted successfully."}
    except Exception as e:
        db.rollback()
        logger.error(f"Failed to delete logs: {e}")
        raise HTTPException(status_code=500, detail=str(e)) from e
