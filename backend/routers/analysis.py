"""
Analysis router for MySQLens.
"""

import logging
from typing import Any, Awaitable

from fastapi import APIRouter, HTTPException, Query

from connection_manager import NotConnectedError
from models import APIResponse
from services.index_advisor import index_advisor_service

logger = logging.getLogger(__name__)

router = APIRouter()


async def run_check(check: Awaitable[Any]) -> Any:
    """Run a check. A check that fails must never look like a check that found nothing."""
    try:
        return await check
    except NotConnectedError as e:
        raise HTTPException(status_code=503, detail=str(e))
    except Exception as e:
        logger.exception("Check failed")
        raise HTTPException(status_code=500, detail=str(e))


@router.get("/indexes/unused")
async def get_unused_indexes(min_size_mb: float = Query(default=1.0, ge=0)):
    """Get unused index recommendations."""
    found = await run_check(index_advisor_service.analyze_unused_indexes(min_size_mb))
    return APIResponse(success=True, message=f"Found {len(found)} unused indexes", data={"recommendations": found})


@router.get("/indexes/redundant")
async def get_redundant_indexes():
    """Get redundant index recommendations."""
    found = await run_check(index_advisor_service.analyze_redundant_indexes())
    return APIResponse(success=True, message=f"Found {len(found)} redundant indexes", data={"recommendations": found})


@router.get("/indexes/missing")
async def get_missing_indexes():
    """Get missing index recommendations."""
    found = await run_check(index_advisor_service.analyze_missing_indexes())
    return APIResponse(success=True, message=f"Found {len(found)} potential index opportunities", data={"recommendations": found})


@router.get("/indexes/full")
async def run_full_index_analysis():
    """Run comprehensive index analysis."""
    return APIResponse(success=True, message="Index analysis completed", data=await run_check(index_advisor_service.run_full_analysis()))


@router.get("/indexes/stats")
async def get_index_stats():
    """Get database index statistics."""
    return APIResponse(success=True, message="Index statistics retrieved", data=await run_check(index_advisor_service.get_database_index_stats()))
