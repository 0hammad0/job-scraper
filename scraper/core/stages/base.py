"""
Base stage class for pipeline architecture.
Provides common queue management, worker pools, and event broadcasting.
"""

import asyncio
import uuid
from abc import ABC, abstractmethod
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, Generic, List, Optional, TypeVar
from pydantic import BaseModel, Field

from core.logger import get_logger


class ItemStatus(str, Enum):
    """Status of a queue item."""
    QUEUED = "queued"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CANCELLED = "cancelled"
    RETRYING = "retrying"


class QueueItem(BaseModel):
    """Model for an item in any stage queue."""
    id: str = Field(default_factory=lambda: str(uuid.uuid4())[:8])
    type: str  # "search", "detail", "save"
    status: ItemStatus = ItemStatus.QUEUED
    data: Dict[str, Any] = Field(default_factory=dict)
    created_at: datetime = Field(default_factory=datetime.utcnow)
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    error: Optional[str] = None
    retries: int = 0
    max_retries: int = 3
    worker_id: Optional[str] = None
    metadata: Dict[str, Any] = Field(default_factory=dict)

    class Config:
        use_enum_values = True

    @property
    def wait_time_ms(self) -> int:
        """Time spent waiting in queue (milliseconds)."""
        if self.started_at:
            return int((self.started_at - self.created_at).total_seconds() * 1000)
        return int((datetime.utcnow() - self.created_at).total_seconds() * 1000)

    @property
    def processing_time_ms(self) -> Optional[int]:
        """Time spent processing (milliseconds)."""
        if self.started_at and self.completed_at:
            return int((self.completed_at - self.started_at).total_seconds() * 1000)
        elif self.started_at:
            return int((datetime.utcnow() - self.started_at).total_seconds() * 1000)
        return None

    def to_event_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for WebSocket events."""
        return {
            "id": self.id,
            "type": self.type,
            "status": self.status,
            "data": self.data,
            "created_at": self.created_at.isoformat(),
            "started_at": self.started_at.isoformat() if self.started_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "error": self.error,
            "retries": self.retries,
            "worker_id": self.worker_id,
            "wait_time_ms": self.wait_time_ms,
            "processing_time_ms": self.processing_time_ms,
            "metadata": self.metadata
        }


T = TypeVar("T")


class BaseStage(ABC, Generic[T]):
    """
    Abstract base class for pipeline stages.

    Each stage has:
    - Input queue for items to process
    - Worker pool for parallel processing
    - Event broadcasting for UI updates
    - Auto-retry with exponential backoff
    """

    def __init__(
        self,
        name: str,
        num_workers: int = 1,
        max_retries: int = 3,
        broadcast_callback: Optional[Callable] = None
    ):
        """
        Initialize the stage.

        Args:
            name: Stage name (search, details, save)
            num_workers: Number of parallel workers
            max_retries: Max retry attempts for failed items
            broadcast_callback: Async callback for broadcasting events
        """
        self.name = name
        self.num_workers = num_workers
        self.max_retries = max_retries
        self.broadcast = broadcast_callback
        self.logger = get_logger(f"stage.{name}")

        # Queue and items tracking
        self._queue: asyncio.Queue[QueueItem] = asyncio.Queue()
        self._items: Dict[str, QueueItem] = {}  # All items by ID
        self._processing: Dict[str, QueueItem] = {}  # Currently processing

        # Workers
        self._workers: List[asyncio.Task] = []
        self._worker_status: Dict[str, Dict[str, Any]] = {}

        # State
        self._running = False
        self._paused = False

        # Stats
        self._stats = {
            "total_queued": 0,
            "total_completed": 0,
            "total_failed": 0,
            "total_retries": 0
        }

        # Next stage to forward completed items
        self._next_stage: Optional["BaseStage"] = None

    def set_next_stage(self, stage: "BaseStage") -> None:
        """Set the next stage in the pipeline."""
        self._next_stage = stage

    def set_broadcast_callback(self, callback: Callable) -> None:
        """Set the broadcast callback."""
        self.broadcast = callback

    async def start(self) -> None:
        """Start the stage workers."""
        if self._running:
            return

        self._running = True
        self._paused = False

        # Create workers
        for i in range(self.num_workers):
            worker_id = f"{self.name}-worker-{i+1}"
            self._worker_status[worker_id] = {
                "id": worker_id,
                "status": "idle",
                "current_item": None,
                "items_processed": 0
            }
            task = asyncio.create_task(self._worker_loop(worker_id))
            self._workers.append(task)

        self.logger.info(f"Stage '{self.name}' started with {self.num_workers} workers")
        await self._emit_event(f"{self.name}_stage_started", {
            "workers": self.num_workers
        })

    async def stop(self) -> None:
        """Stop the stage workers gracefully."""
        self._running = False

        # Cancel all workers
        for worker in self._workers:
            worker.cancel()

        # Wait for workers to finish
        if self._workers:
            await asyncio.gather(*self._workers, return_exceptions=True)

        self._workers = []
        self.logger.info(f"Stage '{self.name}' stopped")

    def pause(self) -> None:
        """Pause processing (workers will finish current item then wait)."""
        self._paused = True
        self.logger.info(f"Stage '{self.name}' paused")

    def resume(self) -> None:
        """Resume processing."""
        self._paused = False
        self.logger.info(f"Stage '{self.name}' resumed")

    async def add_item(self, data: Dict[str, Any], metadata: Optional[Dict[str, Any]] = None) -> QueueItem:
        """
        Add an item to the queue.

        Args:
            data: Item data
            metadata: Optional metadata

        Returns:
            The created QueueItem
        """
        item = QueueItem(
            type=self.name,
            data=data,
            metadata=metadata or {},
            max_retries=self.max_retries
        )

        self._items[item.id] = item
        await self._queue.put(item)
        self._stats["total_queued"] += 1

        self.logger.debug(f"Item {item.id} added to {self.name} queue")

        await self._emit_event(f"{self.name}_item_queued", {
            "item": item.to_event_dict(),
            "queue_size": self._queue.qsize(),
            "position": self._queue.qsize()
        })

        return item

    async def add_items(self, items_data: List[Dict[str, Any]]) -> List[QueueItem]:
        """Add multiple items to the queue."""
        items = []
        for data in items_data:
            item = await self.add_item(data)
            items.append(item)
        return items

    async def cancel_item(self, item_id: str) -> bool:
        """Cancel a queued item."""
        item = self._items.get(item_id)
        if not item:
            return False

        if item.status == ItemStatus.QUEUED:
            item.status = ItemStatus.CANCELLED
            item.completed_at = datetime.utcnow()

            await self._emit_event(f"{self.name}_item_cancelled", {
                "item": item.to_event_dict()
            })
            return True

        return False

    async def cancel_items_by_search_id(self, search_item_id: str) -> int:
        """
        Cancel all queued items belonging to a specific search.

        Args:
            search_item_id: The search item ID to cancel items for

        Returns:
            Number of items cancelled
        """
        cancelled_count = 0
        for item in list(self._items.values()):
            # Check if item belongs to this search
            item_search_id = item.data.get("search_item_id") or item.metadata.get("source_item_id")
            if item_search_id == search_item_id and item.status == ItemStatus.QUEUED:
                item.status = ItemStatus.CANCELLED
                item.completed_at = datetime.utcnow()
                cancelled_count += 1
                self.logger.debug(f"Cancelled item {item.id} for search {search_item_id}")

        if cancelled_count > 0:
            await self._emit_event(f"{self.name}_items_cancelled", {
                "search_item_id": search_item_id,
                "cancelled_count": cancelled_count
            })

        return cancelled_count

    async def retry_item(self, item_id: str) -> bool:
        """Retry a failed item."""
        item = self._items.get(item_id)
        if not item or item.status != ItemStatus.FAILED:
            return False

        # Reset item for retry
        item.status = ItemStatus.QUEUED
        item.started_at = None
        item.completed_at = None
        item.error = None
        item.worker_id = None
        item.retries += 1
        item.created_at = datetime.utcnow()

        await self._queue.put(item)
        self._stats["total_retries"] += 1

        await self._emit_event(f"{self.name}_item_retry", {
            "item": item.to_event_dict()
        })

        return True

    def get_item(self, item_id: str) -> Optional[QueueItem]:
        """Get an item by ID."""
        return self._items.get(item_id)

    def get_queue_items(self) -> List[QueueItem]:
        """Get all items currently in queue (waiting)."""
        return [
            item for item in self._items.values()
            if item.status == ItemStatus.QUEUED
        ]

    def get_processing_items(self) -> List[QueueItem]:
        """Get all items currently being processed."""
        return list(self._processing.values())

    def get_completed_items(self, limit: int = 50) -> List[QueueItem]:
        """Get completed items (most recent first)."""
        completed = [
            item for item in self._items.values()
            if item.status == ItemStatus.COMPLETED
        ]
        return sorted(completed, key=lambda x: x.completed_at or datetime.min, reverse=True)[:limit]

    def get_failed_items(self) -> List[QueueItem]:
        """Get all failed items."""
        return [
            item for item in self._items.values()
            if item.status == ItemStatus.FAILED
        ]

    def get_status(self) -> Dict[str, Any]:
        """Get stage status."""
        return {
            "name": self.name,
            "running": self._running,
            "paused": self._paused,
            "queue_size": self._queue.qsize(),
            "processing_count": len(self._processing),
            "workers": list(self._worker_status.values()),
            "stats": self._stats.copy(),
            "queued_items": [item.to_event_dict() for item in self.get_queue_items()],
            "processing_items": [item.to_event_dict() for item in self.get_processing_items()]
        }

    def get_stats(self) -> Dict[str, Any]:
        """Get stage statistics."""
        return {
            **self._stats,
            "queue_size": self._queue.qsize(),
            "processing_count": len(self._processing),
            "workers_active": sum(1 for w in self._worker_status.values() if w["status"] == "processing")
        }

    def clear_completed(self) -> int:
        """Remove completed items from tracking."""
        to_remove = [
            item_id for item_id, item in self._items.items()
            if item.status in (ItemStatus.COMPLETED, ItemStatus.CANCELLED)
        ]
        for item_id in to_remove:
            del self._items[item_id]
        return len(to_remove)

    async def _worker_loop(self, worker_id: str) -> None:
        """Worker loop that processes items from the queue."""
        self.logger.debug(f"Worker {worker_id} started")

        while self._running:
            try:
                # Wait if paused
                while self._paused and self._running:
                    await asyncio.sleep(0.1)

                if not self._running:
                    break

                # Get item from queue with timeout
                try:
                    item = await asyncio.wait_for(self._queue.get(), timeout=0.5)
                except asyncio.TimeoutError:
                    continue

                # Skip cancelled items
                if item.status == ItemStatus.CANCELLED:
                    self._queue.task_done()
                    continue

                # Process the item
                await self._process_item(item, worker_id)
                self._queue.task_done()

            except asyncio.CancelledError:
                break
            except Exception as e:
                self.logger.error(f"Worker {worker_id} error: {e}")
                await asyncio.sleep(1)

        self.logger.debug(f"Worker {worker_id} stopped")

    async def _process_item(self, item: QueueItem, worker_id: str) -> None:
        """Process a single item."""
        # Update item status
        item.status = ItemStatus.PROCESSING
        item.started_at = datetime.utcnow()
        item.worker_id = worker_id
        self._processing[item.id] = item

        # Update worker status
        self._worker_status[worker_id]["status"] = "processing"
        self._worker_status[worker_id]["current_item"] = item.id

        await self._emit_event(f"{self.name}_item_started", {
            "item": item.to_event_dict(),
            "worker_id": worker_id
        })

        try:
            # Process the item with a master timeout (implemented by subclass)
            # 120 seconds max for any single item processing
            result = await asyncio.wait_for(
                self.process(item),
                timeout=120.0
            )

            # Mark as completed
            item.status = ItemStatus.COMPLETED
            item.completed_at = datetime.utcnow()
            item.metadata["result"] = result

            self._stats["total_completed"] += 1
            self._worker_status[worker_id]["items_processed"] += 1

            await self._emit_event(f"{self.name}_item_completed", {
                "item": item.to_event_dict(),
                "result": result
            })

            # Forward to next stage if configured
            if self._next_stage and result:
                await self._forward_to_next_stage(item, result)

        except asyncio.TimeoutError:
            self.logger.error(f"Item {item.id} TIMEOUT - master timeout of 120s exceeded")
            # Don't retry timeout errors - mark as failed immediately
            item.status = ItemStatus.FAILED
            item.completed_at = datetime.utcnow()
            item.error = "Processing timeout exceeded"
            self._stats["total_failed"] += 1

            await self._emit_event(f"{self.name}_item_failed", {
                "item": item.to_event_dict(),
                "error": "Processing timeout exceeded",
                "search_item_id": item.data.get("search_item_id") if item.data else None,
                "job_id": item.data.get("job_id") if item.data else None
            })

        except Exception as e:
            self.logger.error(f"Item {item.id} processing error: {e}")

            # Check if should retry (but not for timeout-like errors)
            if item.retries < item.max_retries and "timeout" not in str(e).lower():
                item.status = ItemStatus.RETRYING
                item.retries += 1
                item.error = str(e)

                # Exponential backoff
                delay = min(2 ** item.retries, 30)

                await self._emit_event(f"{self.name}_item_retrying", {
                    "item": item.to_event_dict(),
                    "retry_number": item.retries,
                    "delay_seconds": delay
                })

                # Re-queue after delay
                asyncio.create_task(self._delayed_retry(item, delay))
                self._stats["total_retries"] += 1
            else:
                # Mark as failed
                item.status = ItemStatus.FAILED
                item.completed_at = datetime.utcnow()
                item.error = str(e)

                self._stats["total_failed"] += 1

                await self._emit_event(f"{self.name}_item_failed", {
                    "item": item.to_event_dict(),
                    "error": str(e),
                    "search_item_id": item.data.get("search_item_id") if item.data else None,
                    "job_id": item.data.get("job_id") if item.data else None
                })

        finally:
            # Remove from processing
            self._processing.pop(item.id, None)

            # Update worker status
            self._worker_status[worker_id]["status"] = "idle"
            self._worker_status[worker_id]["current_item"] = None

    async def _delayed_retry(self, item: QueueItem, delay: float) -> None:
        """Re-queue an item after a delay."""
        await asyncio.sleep(delay)

        if item.status == ItemStatus.RETRYING:
            item.status = ItemStatus.QUEUED
            item.started_at = None
            item.worker_id = None
            await self._queue.put(item)

    async def _forward_to_next_stage(self, item: QueueItem, result: Any) -> None:
        """Forward processed item to the next stage."""
        if not self._next_stage:
            return

        # Result can be a single item or list of items
        if isinstance(result, list):
            for r in result:
                await self._next_stage.add_item(
                    data=r,
                    metadata={"source_item_id": item.id, "source_stage": self.name}
                )
        else:
            await self._next_stage.add_item(
                data=result,
                metadata={"source_item_id": item.id, "source_stage": self.name}
            )

    async def _emit_event(self, event_type: str, data: Dict[str, Any]) -> None:
        """Emit an event via broadcast callback."""
        if self.broadcast:
            try:
                event = {
                    "type": event_type,
                    "data": {
                        **data,
                        "stage": self.name,
                        "timestamp": datetime.utcnow().isoformat()
                    }
                }
                await self.broadcast(event)
            except Exception as e:
                self.logger.debug(f"Broadcast error: {e}")

    @abstractmethod
    async def process(self, item: QueueItem) -> Any:
        """
        Process a single item. Must be implemented by subclasses.

        Args:
            item: The queue item to process

        Returns:
            Result data to forward to next stage (or None)
        """
        pass
