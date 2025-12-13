"""
Request queue manager for handling multiple scrape requests.
Queues requests and processes them sequentially.
"""

import asyncio
import uuid
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional
from pydantic import BaseModel, Field

from core.logger import get_logger

logger = get_logger("request_queue")


class RequestStatus(str, Enum):
    """Status of a scrape request."""
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"


class ScrapeRequest(BaseModel):
    """Model for a queued scrape request."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    query: str
    limit: int = 20
    filters: Dict[str, Any] = Field(default_factory=dict)
    status: RequestStatus = RequestStatus.PENDING
    created_at: datetime = Field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error: Optional[str] = None
    result: Optional[Dict[str, Any]] = None

    class Config:
        use_enum_values = True


class RequestQueueManager:
    """
    Manages a queue of scrape requests and processes them sequentially.

    Features:
    - Queue multiple scrape requests
    - Process requests one at a time
    - Track request status
    - Cancel pending requests
    - Broadcast status updates via callback
    """

    def __init__(self, orchestrator, broadcast_callback: Optional[Callable] = None):
        """
        Initialize the request queue manager.

        Args:
            orchestrator: The Orchestrator instance for running scrapes
            broadcast_callback: Async callback for broadcasting updates
        """
        self.orchestrator = orchestrator
        self.broadcast = broadcast_callback

        self._queue: asyncio.Queue[ScrapeRequest] = asyncio.Queue()
        self._requests: Dict[str, ScrapeRequest] = {}  # All requests by ID
        self._current_request: Optional[ScrapeRequest] = None
        self._worker_task: Optional[asyncio.Task] = None
        self._running = False

    def start(self):
        """Start the queue worker."""
        if not self._running:
            self._running = True
            self._worker_task = asyncio.create_task(self._worker())
            logger.info("Request queue worker started")

    def stop(self):
        """Stop the queue worker."""
        self._running = False
        if self._worker_task:
            self._worker_task.cancel()
            self._worker_task = None
        logger.info("Request queue worker stopped")

    async def add_request(
        self,
        query: str,
        limit: int = 20,
        filters: Optional[Dict[str, Any]] = None
    ) -> ScrapeRequest:
        """
        Add a new scrape request to the queue.

        Args:
            query: Search query
            limit: Max jobs to scrape
            filters: Search filters

        Returns:
            The created ScrapeRequest
        """
        request = ScrapeRequest(
            query=query,
            limit=limit,
            filters=filters or {}
        )

        self._requests[request.id] = request
        await self._queue.put(request)

        logger.info(f"Request {request.id} added to queue: '{query}' (limit={limit})")

        # Broadcast queue update
        await self._broadcast_event("request_queued", {
            "request_id": request.id,
            "query": query,
            "limit": limit,
            "position": self._queue.qsize(),
            "timestamp": datetime.utcnow().isoformat()
        })

        return request

    async def cancel_request(self, request_id: str) -> bool:
        """
        Cancel a pending request.

        Args:
            request_id: ID of the request to cancel

        Returns:
            True if cancelled, False if not found or not cancellable
        """
        request = self._requests.get(request_id)
        if not request:
            return False

        if request.status == RequestStatus.PENDING:
            request.status = RequestStatus.CANCELLED
            request.completed_at = datetime.utcnow()

            logger.info(f"Request {request_id} cancelled")

            await self._broadcast_event("request_cancelled", {
                "request_id": request_id,
                "timestamp": datetime.utcnow().isoformat()
            })

            return True
        elif request.status == RequestStatus.RUNNING:
            # Stop the orchestrator
            self.orchestrator.stop()
            request.status = RequestStatus.CANCELLED
            request.completed_at = datetime.utcnow()

            logger.info(f"Running request {request_id} stopped")

            await self._broadcast_event("request_cancelled", {
                "request_id": request_id,
                "was_running": True,
                "timestamp": datetime.utcnow().isoformat()
            })

            return True

        return False

    def get_request(self, request_id: str) -> Optional[ScrapeRequest]:
        """Get a request by ID."""
        return self._requests.get(request_id)

    def get_queue_status(self) -> Dict[str, Any]:
        """Get current queue status."""
        pending = [r for r in self._requests.values() if r.status == RequestStatus.PENDING]
        completed = [r for r in self._requests.values() if r.status == RequestStatus.COMPLETED]
        failed = [r for r in self._requests.values() if r.status == RequestStatus.FAILED]

        return {
            "queue_size": self._queue.qsize(),
            "current_request": self._current_request.model_dump() if self._current_request else None,
            "pending_count": len(pending),
            "completed_count": len(completed),
            "failed_count": len(failed),
            "pending_requests": [
                {"id": r.id, "query": r.query, "limit": r.limit, "created_at": r.created_at.isoformat()}
                for r in pending
            ],
            "is_processing": self._current_request is not None
        }

    def get_all_requests(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get all requests (most recent first)."""
        sorted_requests = sorted(
            self._requests.values(),
            key=lambda r: r.created_at,
            reverse=True
        )[:limit]

        return [r.model_dump() for r in sorted_requests]

    def clear_completed(self) -> int:
        """Remove completed/failed/cancelled requests from history."""
        to_remove = [
            rid for rid, r in self._requests.items()
            if r.status in (RequestStatus.COMPLETED, RequestStatus.FAILED, RequestStatus.CANCELLED)
        ]
        for rid in to_remove:
            del self._requests[rid]
        return len(to_remove)

    async def _worker(self):
        """Background worker that processes requests from the queue."""
        logger.info("Queue worker started")

        while self._running:
            try:
                # Get next request (with timeout to allow checking _running flag)
                try:
                    request = await asyncio.wait_for(self._queue.get(), timeout=1.0)
                except asyncio.TimeoutError:
                    continue

                # Skip cancelled requests
                if request.status == RequestStatus.CANCELLED:
                    self._queue.task_done()
                    continue

                # Process the request
                self._current_request = request
                request.status = RequestStatus.RUNNING
                request.started_at = datetime.utcnow()

                logger.info(f"Processing request {request.id}: '{request.query}'")

                await self._broadcast_event("request_started", {
                    "request_id": request.id,
                    "query": request.query,
                    "limit": request.limit,
                    "queue_remaining": self._queue.qsize(),
                    "timestamp": datetime.utcnow().isoformat()
                })

                try:
                    # Create callbacks for this request
                    async def progress_cb(stage, current, total, message):
                        await self._broadcast_event("progress", {
                            "request_id": request.id,
                            "stage": stage,
                            "current": current,
                            "total": total,
                            "message": message,
                            "percentage": round((current / total * 100) if total > 0 else 0, 1)
                        })

                    async def event_cb(event_type, data):
                        data["request_id"] = request.id
                        await self._broadcast_event(event_type, data)

                    # Run the scrape
                    result = await self.orchestrator.run(
                        query=request.query,
                        limit=request.limit,
                        filters=request.filters,
                        fetch_details=True,
                        progress_callback=progress_cb,
                        event_callback=event_cb
                    )

                    request.status = RequestStatus.COMPLETED
                    request.result = result.to_dict()

                    logger.info(f"Request {request.id} completed: {result.jobs_scraped} jobs")

                    await self._broadcast_event("request_completed", {
                        "request_id": request.id,
                        "result": result.to_dict(),
                        "queue_remaining": self._queue.qsize(),
                        "timestamp": datetime.utcnow().isoformat()
                    })

                except Exception as e:
                    request.status = RequestStatus.FAILED
                    request.error = str(e)

                    logger.error(f"Request {request.id} failed: {e}")

                    await self._broadcast_event("request_failed", {
                        "request_id": request.id,
                        "error": str(e),
                        "queue_remaining": self._queue.qsize(),
                        "timestamp": datetime.utcnow().isoformat()
                    })

                finally:
                    request.completed_at = datetime.utcnow()
                    self._current_request = None
                    self._queue.task_done()

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Queue worker error: {e}")
                await asyncio.sleep(1)

        logger.info("Queue worker stopped")

    async def _broadcast_event(self, event_type: str, data: Dict[str, Any]):
        """Broadcast an event if callback is configured."""
        if self.broadcast:
            try:
                await self.broadcast({"type": event_type, "data": data})
            except Exception as e:
                logger.debug(f"Broadcast error: {e}")
