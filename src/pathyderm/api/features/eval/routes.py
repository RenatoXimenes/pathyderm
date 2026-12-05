import asyncio
import sys

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel

from pathyderm.api.auth.jwt_handler import get_current_active_user

router = APIRouter()


class BenchmarkRequest(BaseModel):
    models: list[str] = ["gpt-4o-mini"]
    limit: int = 5


@router.post("/run_comprehensive")
async def run_comprehensive_benchmark(
    request: BenchmarkRequest, current_user=Depends(get_current_active_user)
):
    """
    Submits a background task to run the comprehensive benchmark script.
    Real-time logs/results are not yet streamed; this is a basic integration.
    """
    cmd = [
        sys.executable,
        "scripts/eval/run_comprehensive_benchmark.py",
        "--models",
        *request.models,
        "--limit",
        str(request.limit),
    ]

    # Run synchronously for now to return result, or better: background task
    # For user immediate feedback validation, we'll run it and capture output
    # Warning: this might timeout for large limits.

    try:
        # Running as subprocess to ensure clean env and isolation
        # Using check_output to get stdout
        # This will block the request. For production, use background tasks + polling.
        # Given "limit" is usually small for testing, blocking might be okay for MVP.

        process = await asyncio.create_subprocess_exec(
            *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
        )

        stdout, stderr = await process.communicate()

        if process.returncode != 0:
            raise HTTPException(status_code=500, detail=f"Benchmark Failed: {stderr.decode()}")

        return {"status": "success", "output": stdout.decode(), "command": " ".join(cmd)}

    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))
