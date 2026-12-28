"""
Main FastAPI application for MySQLens backend.
Provides health endpoints, CORS configuration.
"""

import logging
import time
from contextlib import asynccontextmanager
from datetime import datetime

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from starlette.middleware.trustedhost import TrustedHostMiddleware

from config import settings
from connection_manager import connection_manager
from storage import init_db
from models import HealthCheck

# Configure logging
logging.basicConfig(
    level=getattr(logging, settings.log_level),
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Global variables
start_time = time.time()


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan manager."""
    # Startup
    logger.info("🚀 Starting MySQLens backend...")
    
    # Initialize SQLite database
    await init_db()
    
    # Target database connection will be established when user provides credentials
    logger.info("✅ Target database connection will be established when user provides credentials")
    
    logger.info("✅ MySQLens backend started successfully")
    
    yield
    
    # Shutdown
    logger.info("🛑 Shutting down MySQLens backend...")
    
    # Close target database connection pool
    await connection_manager.disconnect()
    logger.info("✅ Target database connection pool closed")
    
    logger.info("✅ MySQLens backend shutdown complete")


# Create FastAPI application
app = FastAPI(
    title="MySQLens API",
    description="AI-assisted MySQL performance optimization service",
    version="1.0.0",
    docs_url="/docs",
    redoc_url="/redoc",
    lifespan=lifespan
)

allowed_origins = [origin.strip() for origin in settings.allowed_origins.split(",") if origin.strip()]


@app.middleware("http")
async def reject_other_sites(request, call_next):
    """
    Refuse requests that a page of another site makes in the user's browser.

    CORS alone only hides the answer from that page: a simple POST would still run.
    """
    origin = request.headers.get("origin")
    if origin and origin not in allowed_origins and origin.split("://")[-1] != request.headers.get("host"):
        return JSONResponse(status_code=403, content={"success": False, "message": "This site may not use the API. See ALLOWED_ORIGINS."})
    return await call_next(request)


# A site can point its own name at 127.0.0.1 to look like the same origin, so check the host name too.
app.add_middleware(TrustedHostMiddleware, allowed_hosts=[host.strip() for host in settings.allowed_hosts.split(",") if host.strip()])

app.add_middleware(
    CORSMiddleware,
    allow_origins=allowed_origins,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Import routers
from routers import metrics, analysis, connection, health
from routers import settings as settings_router

# Include routers with /api prefix
app.include_router(connection.router, prefix="/api/connection", tags=["connection"])
app.include_router(metrics.router, prefix="/api/metrics", tags=["metrics"])
app.include_router(analysis.router, prefix="/api/analysis", tags=["analysis"])
app.include_router(health.router, prefix="/api/health", tags=["health"])
app.include_router(settings_router.router, prefix="/api/settings", tags=["settings"])


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "message": "MySQLens API",
        "version": "1.0.0",
        "docs": "/docs",
        "health": "/health"
    }


@app.get("/health", response_model=HealthCheck)
async def health_check():
    """Health check endpoint."""
    try:
        # Check database health
        db_healthy = await connection_manager.check_connection_health()
        
        # Check LLM availability (check if any LLM provider is configured)
        llm_healthy = bool(
            settings.openai_api_key or 
            settings.gemini_api_key or 
            settings.deepseek_api_key or 
            settings.ollama_base_url
        )
        
        # Determine overall status
        status = "healthy" if db_healthy else "unhealthy"
        
        return HealthCheck(
            status=status,
            timestamp=datetime.utcnow(),
            database=db_healthy,
            llm=llm_healthy,
            version="1.0.0",
            uptime=time.time() - start_time
        )
        
    except Exception as e:
        logger.error(f"Health check failed: {e}")
        return HealthCheck(
            status="unhealthy",
            timestamp=datetime.utcnow(),
            database=False,
            llm=False,
            version="1.0.0",
            uptime=time.time() - start_time
        )


@app.get("/api/health")
async def api_health():
    """API health check endpoint."""
    return await health_check()


# Error handlers
@app.exception_handler(Exception)
async def global_exception_handler(request, exc):
    """Global exception handler."""
    logger.error(f"Unhandled exception: {exc}")
    return JSONResponse(
        status_code=500,
        content={
            "success": False,
            "message": "Internal server error",
            "error": str(exc) if settings.debug else "An unexpected error occurred"
        }
    )


@app.exception_handler(HTTPException)
async def http_exception_handler(request, exc):
    """HTTP exception handler."""
    return JSONResponse(
        status_code=exc.status_code,
        content={
            "success": False,
            "message": exc.detail,
            "error": str(exc)
        }
    )


if __name__ == "__main__":
    import uvicorn
    
    uvicorn.run(
        "main:app",
        host=settings.backend_host,
        port=settings.backend_port,
        reload=settings.backend_reload,
        log_level=settings.log_level.lower()
    )
