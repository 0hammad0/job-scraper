"""
FastAPI application with REST endpoints and Web UI for Dice.com job scraping.
Provides /scrape endpoint and a dashboard at root.
Uses browser-based scraping with Playwright/Selenium fallback.
"""

import sys
from pathlib import Path

# Add parent directory to path for module imports
PROJECT_ROOT = Path(__file__).parent.parent
sys.path.insert(0, str(PROJECT_ROOT))

import asyncio
import platform
import functools

# Windows-specific workaround for asyncio ConnectionResetError
if platform.system() == 'Windows':
    try:
        from asyncio.proactor_events import _ProactorBasePipeTransport
        
        def silence_event_loop_closed(func):
            @functools.wraps(func)
            def wrapper(self, *args, **kwargs):
                try:
                    return func(self, *args, **kwargs)
                except (ConnectionResetError, OSError) as e:
                    # WinError 10054: An existing connection was forcibly closed
                    if getattr(e, 'winerror', 0) == 10054:
                        pass
                    else:
                        raise
            return wrapper

        _ProactorBasePipeTransport._call_connection_lost = silence_event_loop_closed(_ProactorBasePipeTransport._call_connection_lost)
    except ImportError:
        pass
from contextlib import asynccontextmanager
from typing import Optional, Dict, Any, List
from datetime import datetime

from fastapi import FastAPI, HTTPException, Query, Request, WebSocket, WebSocketDisconnect
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

from config.settings import get_settings
from core.logger import setup_logging, get_logger, add_log_callback, remove_log_callback
from core.pipeline import PipelineManager
from db.mongo import MongoDB
from scraper.proxy_manager import ProxyManager
from scraper.schema import ScrapeResult, JobDetail, ScrapeStats
from sources import SourceRegistry

# Import sources to register them with the registry
import sources.dice
import sources.jobspy_source


# Initialize settings
settings = get_settings()

# Initialize logger
logger = get_logger(__name__)

# Global instances
db: Optional[MongoDB] = None
pipeline: Optional[PipelineManager] = None
proxy_manager: Optional[ProxyManager] = None
last_scrape_result: Optional[ScrapeResult] = None
scraped_jobs: List[JobDetail] = []


# WebSocket connection manager
class ConnectionManager:
    def __init__(self):
        self.active_connections: List[WebSocket] = []

    async def connect(self, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.append(websocket)
        logger.info(f"WebSocket connected. Total: {len(self.active_connections)}")

    def disconnect(self, websocket: WebSocket):
        if websocket in self.active_connections:
            self.active_connections.remove(websocket)
        logger.info(f"WebSocket disconnected. Total: {len(self.active_connections)}")

    async def broadcast(self, message: Dict[str, Any]):
        disconnected = []
        for connection in self.active_connections:
            try:
                await connection.send_json(message)
            except Exception:
                disconnected.append(connection)
        for conn in disconnected:
            if conn in self.active_connections:
                self.active_connections.remove(conn)

manager = ConnectionManager()


# Request/Response models
class ScrapeResponse(BaseModel):
    status: str
    message: str
    total_found: int = 0
    jobs_scraped: int = 0
    jobs_saved: int = 0
    errors: int = 0
    duration_seconds: float = 0.0
    jobs: List[Dict[str, Any]] = []


# Lifespan context manager
@asynccontextmanager
async def lifespan(app: FastAPI):
    """Initialize and cleanup resources."""
    global db, pipeline, proxy_manager

    # Startup
    logger.info("Starting FastAPI application...")
    setup_logging("dice_scraper", settings.log_level, settings.log_dir, settings.log_retention_days)

    # Initialize directories
    settings.ensure_directories()

    # Initialize proxy manager (optional - can be configured via environment)
    proxy_manager = ProxyManager(enabled=False)  # Enable and add proxies if needed

    # Initialize database
    db = MongoDB(settings.mongo_uri, settings.mongo_db, settings.mongo_collection)
    try:
        connected = await db.connect()
        if connected:
            logger.info("Connected to MongoDB successfully")
        else:
            logger.warning("MongoDB connection failed - continuing without database")
            db = None
    except Exception as e:
        logger.error(f"Failed to connect to MongoDB: {e}")
        logger.warning("Continuing without database connection")
        db = None

    # Initialize multi-stage pipeline
    pipeline = PipelineManager(
        mongodb=db,
        proxy_manager=proxy_manager,
        headless=True,
        detail_workers=1,  # 1 browser worker (Playwright for reliable fetching)
        save_workers=2,    # 2 parallel workers for saving
        broadcast_callback=manager.broadcast
    )
    await pipeline.start()
    logger.info("Multi-stage pipeline started (Search -> Details -> Save)")

    # Broadcast initial system status (including database connection)
    await manager.broadcast({
        "type": "system_status",
        "data": {
            "database_connected": db is not None,
            "pipeline_running": True,
            "timestamp": datetime.utcnow().isoformat()
        }
    })

    # Register log callback for WebSocket broadcasting
    async def log_broadcast(log_entry: Dict[str, Any]):
        await manager.broadcast({"type": "log", "data": log_entry})

    def log_callback(log_entry: Dict[str, Any]):
        try:
            loop = asyncio.get_running_loop()
            loop.create_task(log_broadcast(log_entry))
        except RuntimeError:
            pass

    add_log_callback(log_callback)

    logger.info(f"FastAPI server ready on http://{settings.api_host}:{settings.api_port}")

    yield

    # Shutdown
    logger.info("Shutting down FastAPI application...")
    remove_log_callback(log_callback)

    if pipeline:
        await pipeline.stop()

    if db:
        await db.disconnect()

    logger.info("FastAPI application shutdown complete")


# Create FastAPI app
app = FastAPI(
    title="Dice.com Job Scraper API",
    description="REST API for scraping Dice.com job listings using browser automation",
    version="2.0.0",
    lifespan=lifespan
)

# Add CORS middleware for frontend
app.add_middleware(
    CORSMiddleware,
    allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount static files
static_dir = PROJECT_ROOT / "static"
if static_dir.exists():
    app.mount("/static", StaticFiles(directory=str(static_dir)), name="static")

# Setup templates
templates_dir = PROJECT_ROOT / "templates"
templates = Jinja2Templates(directory=str(templates_dir)) if templates_dir.exists() else None


@app.get("/", response_class=HTMLResponse)
async def root(request: Request):
    """Serve the dashboard UI."""
    if templates:
        return templates.TemplateResponse("index.html", {"request": request})
    else:
        return HTMLResponse(content="""
        <!DOCTYPE html>
        <html>
        <head><title>Dice.com Job Scraper</title></head>
        <body>
            <h1>Dice.com Job Scraper API</h1>
            <p>API is running. Visit <a href="/docs">/docs</a> for API documentation.</p>
            <p>Or use the <a href="/api">/api</a> endpoint for info.</p>
        </body>
        </html>
        """)


@app.get("/api")
async def api_info():
    """API info endpoint."""
    return {
        "name": "Multi-Source Job Scraper API",
        "version": "2.1.0",
        "scraping_method": "Browser automation (Dice) + JobSpy (LinkedIn, Indeed, Glassdoor, ZipRecruiter)",
        "endpoints": {
            "/scrape": "GET - Scrape jobs (params: title, limit, source)",
            "/sources": "GET - List available job sources",
            "/health": "GET - Health check",
            "/status": "GET - Scraping status",
            "/jobs": "GET - Get stored jobs",
            "/stats": "GET - System statistics",
            "/ws": "WebSocket - Real-time updates"
        }
    }


@app.get("/sources")
async def list_sources():
    """
    List all available job sources.

    Returns source configurations including:
    - id: Source identifier
    - name: Display name
    - description: Source description
    - supported_filters: Available filter options
    """
    sources = SourceRegistry.list_sources()
    configs = []

    for source_name in sources:
        config = SourceRegistry.get_config(source_name)
        if config:
            configs.append({
                "id": config.id,
                "name": config.name,
                "display_name": config.display_name,
                "description": config.description,
                "icon": config.icon,
                "color": config.color,
                "requires_browser": config.requires_browser,
                "max_results": config.max_results,
                "supported_filters": [
                    {
                        "name": f.name,
                        "display_name": f.display_name,
                        "type": f.type,
                        "options": f.options,
                        "default": f.default
                    }
                    for f in config.supported_filters
                ]
            })

    return {
        "sources": configs,
        "total": len(configs)
    }


@app.get("/health")
async def health_check():
    """Health check endpoint."""
    db_connected = db is not None and db.client is not None

    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "database_connected": db_connected,
        "pipeline_running": pipeline._running if pipeline else False
    }


class PipelineScrapeResponse(BaseModel):
    """Response for pipeline scrape request."""
    status: str
    message: str
    item_id: str
    stage: str


@app.get("/scrape", response_model=PipelineScrapeResponse)
async def scrape_jobs(
    title: str = Query(..., min_length=1, max_length=200, description="Job title/keyword to search"),
    limit: int = Query(20, ge=1, le=100, description="Maximum number of jobs to scrape"),
    source: str = Query("dice", description="Job source: dice, linkedin, indeed, glassdoor, ziprecruiter")
):
    """
    Add a scrape job to the pipeline.

    - **title**: Job title or keyword to search for (required)
    - **limit**: Maximum number of jobs to return (1-100, default 20)
    - **source**: Job source (dice, linkedin, indeed, glassdoor, ziprecruiter)

    Returns item ID. Progress is sent via WebSocket in real-time.
    """
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    # Validate source
    valid_sources = SourceRegistry.list_sources()
    if source.lower() not in valid_sources:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid source '{source}'. Available sources: {', '.join(valid_sources)}"
        )

    logger.info(f"Adding to pipeline: title='{title}', limit={limit}, source={source}")

    # Add to search stage with source
    item = await pipeline.add_search(query=title, limit=limit, source=source.lower())

    # Track this scrape for completion detection
    pipeline._active_scrapes[item.id] = {
        "expected": 0,  # Will be updated when search completes
        "scraped": 0,   # Jobs that completed details stage
        "saved": 0,
        "errors": 0,
        "query": title,
        "filters": {},
        "source": source.lower(),
        "started_at": datetime.utcnow().isoformat() + "Z"
    }

    return PipelineScrapeResponse(
        status="queued",
        message=f"Search for '{title}' on {source} added to pipeline",
        item_id=item.id,
        stage="search"
    )


@app.get("/scrape/{item_id}/status")
async def get_scrape_status(item_id: str):
    """
    Get status of a specific scrape request.

    - **item_id**: The item ID returned when scrape was queued

    Returns current progress if active, or completed status if done.
    """
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    if item_id in pipeline._active_scrapes:
        scrape_info = pipeline._active_scrapes[item_id]
        return {
            "status": "active",
            "item_id": item_id,
            "query": scrape_info.get("query", ""),
            "expected": scrape_info.get("expected", 0),
            "scraped": scrape_info.get("scraped", 0),
            "saved": scrape_info.get("saved", 0),
            "errors": scrape_info.get("errors", 0),
            "started_at": scrape_info.get("started_at"),
            "progress_percent": (
                (scrape_info.get("saved", 0) / scrape_info.get("expected", 1)) * 100
                if scrape_info.get("expected", 0) > 0 else 0
            )
        }

    # Not in active scrapes - either completed or not found
    # Check if item exists in pipeline (might be queued or processing)
    item = pipeline.get_item(item_id)
    if item:
        return {
            "status": "processing",
            "item_id": item_id,
            "stage": item.stage if hasattr(item, 'stage') else "unknown",
            "item_status": item.status.value if hasattr(item.status, 'value') else str(item.status)
        }

    return {"status": "completed_or_not_found", "item_id": item_id}


# =====================
# Pipeline Endpoints
# =====================

@app.get("/pipeline")
async def get_pipeline_status():
    """Get full pipeline status (all stages, queues, workers)."""
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    return pipeline.get_status()


@app.get("/pipeline/stats")
async def get_pipeline_stats():
    """Get pipeline statistics and throughput."""
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    return pipeline.get_stats()


@app.get("/pipeline/queues")
async def get_pipeline_queues():
    """Get all queue contents (items waiting and processing)."""
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    return pipeline.get_queues()


@app.get("/pipeline/activity")
async def get_activity_feed(limit: int = Query(50, ge=1, le=200)):
    """Get recent activity feed (all events)."""
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    return {"events": pipeline.get_activity_feed(limit=limit)}


@app.get("/pipeline/failed")
async def get_failed_items():
    """Get all failed items by stage."""
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    return pipeline.get_failed_items()


@app.get("/pipeline/item/{item_id}")
async def get_pipeline_item(item_id: str):
    """Get status of a specific item in any stage."""
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    item = pipeline.get_item(item_id)
    if not item:
        raise HTTPException(status_code=404, detail=f"Item {item_id} not found")

    return item.to_event_dict()


@app.post("/pipeline/item/{item_id}/retry")
async def retry_pipeline_item(item_id: str):
    """Retry a failed item."""
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    success = await pipeline.retry_item(item_id)
    if not success:
        raise HTTPException(
            status_code=400,
            detail=f"Item {item_id} not found or cannot be retried"
        )

    return {"status": "retrying", "item_id": item_id}


@app.delete("/pipeline/item/{item_id}")
async def cancel_pipeline_item(item_id: str):
    """Cancel a queued item."""
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    success = await pipeline.cancel_item(item_id)
    if not success:
        raise HTTPException(
            status_code=400,
            detail=f"Item {item_id} not found or cannot be cancelled"
        )

    return {"status": "cancelled", "item_id": item_id}


@app.post("/pipeline/pause")
async def pause_pipeline():
    """Pause the pipeline (workers finish current item then wait)."""
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    pipeline.pause()
    return {"status": "paused"}


@app.post("/pipeline/resume")
async def resume_pipeline():
    """Resume the pipeline."""
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    pipeline.resume()
    return {"status": "resumed"}


@app.delete("/pipeline/completed")
async def clear_completed_items():
    """Clear completed items from all stages."""
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    cleared = pipeline.clear_completed()
    return {"status": "success", "cleared": cleared}


@app.get("/pipeline/state")
async def get_pipeline_state():
    """Get complete pipeline state for frontend sync on page load/reconnect."""
    if not pipeline:
        raise HTTPException(status_code=500, detail="Pipeline not initialized")

    return {
        "running": pipeline._running,
        "paused": pipeline._paused,
        "active_scrapes": pipeline._active_scrapes,
        "stats": pipeline.get_stats(),
        "queues": pipeline.get_queues(),
        "activity": pipeline.get_activity_feed(limit=50)
    }


@app.get("/status")
async def get_status():
    """Get current scraping status."""
    db_connected = db is not None and db.client is not None

    return {
        "running": pipeline._running if pipeline else False,
        "paused": pipeline._paused if pipeline else False,
        "database_connected": db_connected,
        "pipeline": pipeline.get_stats() if pipeline else None
    }


@app.get("/jobs")
async def get_jobs(
    limit: int = Query(100, ge=1, le=1000),
    skip: int = Query(0, ge=0),
    query: Optional[str] = Query(None, description="Search in job title")
):
    """Get jobs from database."""
    if db is None:
        raise HTTPException(status_code=503, detail="Database not connected")

    jobs = await db.get_recent_jobs(limit=limit, query=query, skip=skip)
    total = await db.count_jobs(query)

    return {
        "jobs": jobs,
        "total": total,
        "limit": limit,
        "skip": skip
    }


# Request model for bulk delete
class DeleteJobsRequest(BaseModel):
    job_ids: Optional[List[str]] = Field(None, description="List of job IDs to delete")
    delete_all: bool = Field(False, description="Delete all jobs if true")


@app.delete("/jobs/{job_id}")
async def delete_single_job(job_id: str):
    """Delete a single job by ID."""
    if db is None:
        raise HTTPException(status_code=503, detail="Database not connected")

    success = await db.delete_job(job_id)
    if not success:
        raise HTTPException(status_code=404, detail="Job not found or already deleted")

    logger.info(f"Deleted job: {job_id}")
    return {"status": "success", "message": f"Job {job_id} deleted", "deleted_count": 1}


@app.delete("/jobs")
async def delete_jobs(request: DeleteJobsRequest):
    """Delete multiple jobs or all jobs."""
    if db is None:
        raise HTTPException(status_code=503, detail="Database not connected")

    if request.delete_all:
        # Delete all jobs
        deleted_count = await db.delete_all_jobs()
        logger.info(f"Deleted all {deleted_count} jobs")
        return {
            "status": "success",
            "message": f"All jobs deleted",
            "deleted_count": deleted_count
        }
    elif request.job_ids:
        # Delete specific jobs
        deleted_count = await db.delete_many_jobs(request.job_ids)
        logger.info(f"Deleted {deleted_count} jobs")
        return {
            "status": "success",
            "message": f"{deleted_count} jobs deleted",
            "deleted_count": deleted_count
        }
    else:
        raise HTTPException(status_code=400, detail="Either job_ids or delete_all must be provided")


@app.get("/stats")
async def get_stats():
    """Get system statistics."""
    stats = {
        "database": db.stats() if db else None,
        "proxy_manager": proxy_manager.stats() if proxy_manager else None
    }

    if pipeline:
        stats["pipeline"] = pipeline.get_stats()

    return stats


@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    """WebSocket endpoint for real-time updates."""
    await manager.connect(websocket)

    # Send current state immediately on connection for frontend sync
    if pipeline:
        try:
            await websocket.send_json({
                "type": "state_sync",
                "data": {
                    "running": pipeline._running,
                    "paused": pipeline._paused,
                    "active_scrapes": pipeline._active_scrapes,
                    "stats": pipeline.get_stats(),
                    "queues": pipeline.get_queues()
                }
            })
        except Exception as e:
            logger.debug(f"Failed to send state_sync: {e}")

    try:
        while True:
            data = await websocket.receive_json()
            msg_type = data.get("type")

            if msg_type == "start":
                # Start scraping - add to pipeline
                payload = data.get("data", {})
                query = payload.get("query", "") or payload.get("title", "")
                limit = payload.get("limit", 20)
                filters = payload.get("filters", {})
                source = payload.get("source", "dice").lower()

                if not query:
                    await websocket.send_json({
                        "type": "error",
                        "data": {"message": "Query/title is required"}
                    })
                    continue

                if not pipeline:
                    await websocket.send_json({
                        "type": "error",
                        "data": {"message": "Pipeline not initialized"}
                    })
                    continue

                # Validate source
                valid_sources = SourceRegistry.list_sources()
                if source not in valid_sources:
                    await websocket.send_json({
                        "type": "error",
                        "data": {"message": f"Invalid source '{source}'. Available: {', '.join(valid_sources)}"}
                    })
                    continue

                # NOTE: Don't clear _active_scrapes - allow multiple concurrent scrapes

                logger.info(f"Adding to pipeline: query='{query}', limit={limit}, source={source}")

                # Add to search stage with source
                item = await pipeline.add_search(query=query, limit=limit, filters=filters, source=source)

                # Track this scrape immediately with current timestamp
                pipeline._active_scrapes[item.id] = {
                    "expected": 0,  # Will be updated when search completes
                    "scraped": 0,   # Jobs that completed details stage
                    "saved": 0,
                    "errors": 0,
                    "query": query,
                    "filters": filters,
                    "source": source,
                    "started_at": datetime.utcnow().isoformat() + "Z"  # UTC timestamp
                }

                await websocket.send_json({
                    "type": "search_item_queued",
                    "data": {
                        "message": f"Search for '{query}' on {source} added to pipeline",
                        "item_id": item.id,
                        "stage": "search",
                        "query": query,
                        "limit": limit,
                        "source": source
                    }
                })

            elif msg_type == "pause":
                # Pause pipeline
                if pipeline:
                    pipeline.pause()
                    await websocket.send_json({
                        "type": "pipeline_paused",
                        "data": {"message": "Pipeline paused"}
                    })

            elif msg_type == "resume":
                # Resume pipeline
                if pipeline:
                    pipeline.resume()
                    await websocket.send_json({
                        "type": "pipeline_resumed",
                        "data": {"message": "Pipeline resumed"}
                    })

            elif msg_type == "stop":
                # Stop scraping - stops current scrape, continues next if available
                if pipeline:
                    payload = data.get("data", {})
                    item_id = payload.get("item_id")  # Optional: specific scrape to stop
                    stop_all = payload.get("stop_all", False)  # Explicitly stop all

                    if stop_all:
                        # Stop ALL scrapes
                        count = len(pipeline._active_scrapes)
                        for scrape_id in list(pipeline._active_scrapes.keys()):
                            await pipeline.cancel_scrape(scrape_id)
                        logger.info(f"Stopped all {count} scrapes")
                        await websocket.send_json({
                            "type": "scrape_stopped",
                            "data": {
                                "message": f"All scrapes stopped ({count} cleared)",
                                "timestamp": datetime.utcnow().isoformat()
                            }
                        })
                    elif item_id and item_id in pipeline._active_scrapes:
                        # Stop specific scrape by ID
                        result = await pipeline.cancel_scrape(item_id)
                        logger.info(f"Stopped scrape: {item_id}")
                        # scrape_stopped event is broadcast by cancel_scrape
                    else:
                        # Stop the current/oldest scrape (default behavior)
                        oldest_scrape_id = pipeline.get_oldest_active_scrape()
                        if oldest_scrape_id:
                            result = await pipeline.cancel_scrape(oldest_scrape_id)
                            logger.info(f"Stopped current scrape: {oldest_scrape_id}")
                            # scrape_stopped event is broadcast by cancel_scrape

                            # If more scrapes remain, notify frontend
                            remaining = len(pipeline._active_scrapes)
                            if remaining > 0:
                                await websocket.send_json({
                                    "type": "scrape_continuing",
                                    "data": {
                                        "message": f"Current scrape stopped. {remaining} scrape(s) remaining.",
                                        "remaining_scrapes": remaining,
                                        "active_scrapes": pipeline._active_scrapes,
                                        "timestamp": datetime.utcnow().isoformat()
                                    }
                                })
                        else:
                            # No active scrapes to stop
                            await websocket.send_json({
                                "type": "scrape_stopped",
                                "data": {
                                    "message": "No active scrapes to stop",
                                    "timestamp": datetime.utcnow().isoformat()
                                }
                            })

            elif msg_type == "cancel":
                # Cancel a specific item
                item_id = data.get("data", {}).get("item_id")
                if item_id and pipeline:
                    success = await pipeline.cancel_item(item_id)
                    await websocket.send_json({
                        "type": "item_cancelled" if success else "error",
                        "data": {
                            "item_id": item_id,
                            "message": "Item cancelled" if success else "Cannot cancel item"
                        }
                    })

            elif msg_type == "retry":
                # Retry a failed item
                item_id = data.get("data", {}).get("item_id")
                if item_id and pipeline:
                    success = await pipeline.retry_item(item_id)
                    await websocket.send_json({
                        "type": "item_retrying" if success else "error",
                        "data": {
                            "item_id": item_id,
                            "message": "Item retrying" if success else "Cannot retry item"
                        }
                    })

            elif msg_type == "pipeline_status":
                # Get full pipeline status
                if pipeline:
                    await websocket.send_json({
                        "type": "pipeline_status",
                        "data": pipeline.get_status()
                    })

            elif msg_type == "pipeline_queues":
                # Get all queue contents
                if pipeline:
                    await websocket.send_json({
                        "type": "pipeline_queues",
                        "data": pipeline.get_queues()
                    })

            elif msg_type == "activity_feed":
                # Get recent activity
                limit = data.get("data", {}).get("limit", 50)
                if pipeline:
                    await websocket.send_json({
                        "type": "activity_feed",
                        "data": {"events": pipeline.get_activity_feed(limit=limit)}
                    })

            elif msg_type == "ping":
                await websocket.send_json({"type": "pong"})

    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception as e:
        logger.error(f"WebSocket error: {e}")
        manager.disconnect(websocket)


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(
        app,
        host=settings.api_host,
        port=settings.api_port,
        log_level=settings.log_level.lower()
    )
