import json
import logging

from pathyderm.db.orm import SessionLocal, TokenLog, UserSettings

logger = logging.getLogger(__name__)


async def log_token_usage_async(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    reasoning_tokens: int,
    total_tokens: int,
    folder_id: int | None = None,
    thread_uuid: str | None = None,
    user_id: int | None = None,
):
    """
    Log execution tokens to database and automatically calculates USD price based on user_settings
    """
    try:
        from fastapi.concurrency import run_in_threadpool

        await run_in_threadpool(
            _sync_log_token_usage,
            model,
            prompt_tokens,
            completion_tokens,
            reasoning_tokens,
            total_tokens,
            folder_id,
            thread_uuid,
            user_id,
        )
    except Exception as e:
        logger.error(f"Failed to submit token log: {e}")


def _sync_log_token_usage(
    model: str,
    prompt_tokens: int,
    completion_tokens: int,
    reasoning_tokens: int,
    total_tokens: int,
    folder_id: int,
    thread_uuid: str,
    user_id: int,
):
    model_lower = model.lower() if model else ""
    if "embed" in model_lower:
        action = "embedding"
    elif thread_uuid:
        action = "chat"
    elif folder_id:
        action = "extraction"
    else:
        action = "other"

    db = SessionLocal()
    try:
        cost_usd = 0.0

        from pathyderm.llm.model_pricing import get_model_cost_rates

        # Load user settings to find pricing model
        settings = db.query(UserSettings).first()
        pricing_dict = {}
        if settings and settings.models_pricing:
            try:
                pricing_dict = json.loads(settings.models_pricing)
            except Exception as e:
                logger.error(f"Error parsing models_pricing: {e}")

        input_cost_per_m, output_cost_per_m = get_model_cost_rates(model, pricing_dict)
        cost_usd = (prompt_tokens * input_cost_per_m / 1_000_000) + (
            completion_tokens * output_cost_per_m / 1_000_000
        )

        log = TokenLog(
            user_id=user_id,
            folder_id=folder_id,
            thread_uuid=thread_uuid,
            model=model,
            action=action,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            reasoning_tokens=reasoning_tokens,
            total_tokens=total_tokens,
            cost_usd=cost_usd,
        )
        db.add(log)
        db.commit()
    except Exception as e:
        logger.error(f"Failed to write token log: {e}")
    finally:
        db.close()
