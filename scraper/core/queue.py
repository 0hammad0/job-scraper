"""
Async task queue for managing scraping jobs.
Wrapper around asyncio.Queue with convenience methods.
"""

import asyncio
from typing import Any, Generic, List, TypeVar

T = TypeVar("T")


class AsyncTaskQueue(Generic[T]):
    """
    Async queue wrapper with convenience methods for task management.

    Provides a simple interface for producer-consumer patterns
    in async scraping workflows.
    """

    def __init__(self, max_size: int = 0):
        """
        Initialize the queue.

        Args:
            max_size: Maximum queue size (0 = unlimited)
        """
        self._queue: asyncio.Queue[T] = asyncio.Queue(maxsize=max_size)
        self._total_added = 0
        self._total_processed = 0

    async def put(self, item: T) -> None:
        """Add an item to the queue."""
        await self._queue.put(item)
        self._total_added += 1

    async def get(self) -> T:
        """Get and remove an item from the queue."""
        item = await self._queue.get()
        return item

    def put_nowait(self, item: T) -> None:
        """Add an item without waiting (raises if full)."""
        self._queue.put_nowait(item)
        self._total_added += 1

    def get_nowait(self) -> T:
        """Get an item without waiting (raises if empty)."""
        return self._queue.get_nowait()

    async def put_many(self, items: List[T]) -> int:
        """
        Add multiple items to the queue.

        Args:
            items: List of items to add

        Returns:
            Number of items added
        """
        for item in items:
            await self._queue.put(item)
            self._total_added += 1
        return len(items)

    def empty(self) -> bool:
        """Check if queue is empty."""
        return self._queue.empty()

    def full(self) -> bool:
        """Check if queue is full (only if max_size > 0)."""
        return self._queue.full()

    def size(self) -> int:
        """Get current queue size."""
        return self._queue.qsize()

    def task_done(self) -> None:
        """Mark a task as completed."""
        self._queue.task_done()
        self._total_processed += 1

    async def join(self) -> None:
        """Wait until all tasks are done."""
        await self._queue.join()

    def stats(self) -> dict:
        """Get queue statistics."""
        return {
            "current_size": self.size(),
            "total_added": self._total_added,
            "total_processed": self._total_processed,
            "pending": self._total_added - self._total_processed,
            "is_empty": self.empty()
        }

    def reset_stats(self) -> None:
        """Reset statistics counters."""
        self._total_added = 0
        self._total_processed = 0


class PriorityTaskQueue(Generic[T]):
    """
    Priority queue for tasks that need ordering.
    Lower priority values are processed first.
    """

    def __init__(self):
        """Initialize the priority queue."""
        self._queue: asyncio.PriorityQueue = asyncio.PriorityQueue()
        self._counter = 0

    async def put(self, item: T, priority: int = 0) -> None:
        """
        Add an item with priority.

        Args:
            item: Item to add
            priority: Priority value (lower = higher priority)
        """
        # Use counter to maintain FIFO order for same priority
        await self._queue.put((priority, self._counter, item))
        self._counter += 1

    async def get(self) -> T:
        """Get the highest priority item."""
        priority, counter, item = await self._queue.get()
        return item

    def empty(self) -> bool:
        """Check if queue is empty."""
        return self._queue.empty()

    def size(self) -> int:
        """Get current queue size."""
        return self._queue.qsize()

    def task_done(self) -> None:
        """Mark a task as completed."""
        self._queue.task_done()

    async def join(self) -> None:
        """Wait until all tasks are done."""
        await self._queue.join()


# Alias for consistency
AsyncQueue = AsyncTaskQueue
