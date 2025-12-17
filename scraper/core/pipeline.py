"""
Pipeline Manager for coordinating multi-stage scraping workflow.
Connects Search -> Details -> Save stages with full visibility.
"""

import asyncio
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from core.logger import get_logger
from core.stages.base import QueueItem, ItemStatus
from core.stages.search_stage import SearchStage
from core.stages.details_stage import DetailsStage
from core.stages.save_stage import SaveStage
from db.mongo import MongoDB
from scraper.proxy_manager import ProxyManager


logger = get_logger("pipeline")


class PipelineManager:
    """
    Manages the complete scraping pipeline with three stages.

    Pipeline flow:
    [Search Queue] -> [Details Queue] -> [Save Queue]

    Features:
    - Full visibility into all queues
    - Real-time event broadcasting
    - Pause/resume control
    - Statistics and throughput tracking
    """

    def __init__(
        self,
        mongodb: Optional[MongoDB] = None,
        proxy_manager: Optional[ProxyManager] = None,
        headless: bool = True,
        detail_workers: int = 1,
        save_workers: int = 2,
        broadcast_callback: Optional[Callable] = None
    ):
        """
        Initialize the pipeline.

        Args:
            mongodb: MongoDB connection for saving jobs
            proxy_manager: Optional proxy manager
            headless: Run browsers in headless mode
            detail_workers: Number of parallel detail fetching workers
            save_workers: Number of parallel save workers
            broadcast_callback: Callback for broadcasting events
        """
        self.broadcast = broadcast_callback

        # Create stages
        self.search_stage = SearchStage(
            proxy_manager=proxy_manager,
            headless=headless,
            broadcast_callback=self._broadcast_wrapper
        )

        self.details_stage = DetailsStage(
            num_workers=detail_workers,
            proxy_manager=proxy_manager,
            headless=headless,
            broadcast_callback=self._broadcast_wrapper
        )

        self.save_stage = SaveStage(
            mongodb=mongodb,
            num_workers=save_workers,
            broadcast_callback=self._broadcast_wrapper
        )

        # Connect stages
        self.search_stage.set_next_stage(self.details_stage)
        self.details_stage.set_next_stage(self.save_stage)

        # State
        self._running = False
        self._paused = False

        # Activity feed (recent events)
        self._activity_feed: List[Dict[str, Any]] = []
        self._max_feed_size = 200

        # Stats tracking
        self._stats_interval_task: Optional[asyncio.Task] = None
        self._start_time: Optional[datetime] = None

        # Scrape completion tracking: {search_item_id: {expected: int, saved: int, query: str}}
        self._active_scrapes: Dict[str, Dict[str, Any]] = {}

    async def _broadcast_wrapper(self, event: Dict[str, Any]) -> None:
        """Wrapper to capture events for activity feed and broadcast."""
        # Add to activity feed
        self._activity_feed.append({
            **event,
            "timestamp": datetime.utcnow().isoformat()
        })

        # Trim feed if too large
        if len(self._activity_feed) > self._max_feed_size:
            self._activity_feed = self._activity_feed[-self._max_feed_size:]

        # Track scrape completion
        await self._track_completion(event)

        # Forward to external broadcast
        if self.broadcast:
            try:
                await self.broadcast(event)
            except Exception as e:
                logger.debug(f"Broadcast error: {e}")

    async def _track_completion(self, event: Dict[str, Any]) -> None:
        """Track scrape completion across stages."""
        event_type = event.get("type", "")
        data = event.get("data", {})

        # When search completes, update expected job count
        if event_type == "search_progress" and data.get("phase") == "complete":
            item_id = data.get("item_id")
            jobs_found = data.get("jobs_found", 0)
            if item_id and jobs_found > 0:
                # Update existing entry or create new one
                if item_id in self._active_scrapes:
                    self._active_scrapes[item_id]["expected"] = jobs_found
                else:
                    # Fallback if entry doesn't exist
                    self._active_scrapes[item_id] = {
                        "expected": jobs_found,
                        "scraped": 0,
                        "saved": 0,
                        "errors": 0,
                        "query": data.get("query", ""),
                        "filters": data.get("filters", {}),
                        "started_at": datetime.utcnow().isoformat() + "Z"
                    }
                logger.info(f"Tracking scrape {item_id}: expecting {jobs_found} jobs")

        # When a job completes details stage (success or failure), increment scraped counter
        # Note: detail_fetch_complete is emitted for both success and failure cases
        # Use job_id to deduplicate (same job shouldn't be counted twice)
        elif event_type == "detail_fetch_complete":
            search_item_id = data.get("search_item_id")
            job_id = data.get("job_id") or data.get("item_id")  # Fallback to item_id
            if search_item_id and search_item_id in self._active_scrapes:
                scrape_info = self._active_scrapes[search_item_id]
                # Initialize tracking sets if not present
                if "_scraped_jobs" not in scrape_info:
                    scrape_info["_scraped_jobs"] = set()
                # Only count if this job hasn't been counted yet (or no job_id to dedupe)
                if not job_id or job_id not in scrape_info["_scraped_jobs"]:
                    if job_id:
                        scrape_info["_scraped_jobs"].add(job_id)
                    scrape_info["scraped"] = scrape_info.get("scraped", 0) + 1
                    logger.debug(f"Detail complete for {search_item_id}: scraped {scrape_info['scraped']}")
                else:
                    logger.debug(f"Detail complete DUPLICATE skipped for {search_item_id}: job_id={job_id}")

        # When a job FAILS in details stage (after all retries), count it as an error
        # This job won't reach the save stage, so we need to count it for completion
        elif event_type == "details_item_failed":
            search_item_id = data.get("search_item_id")
            job_id = data.get("job_id") or data.get("item_id")
            if search_item_id and search_item_id in self._active_scrapes:
                scrape_info = self._active_scrapes[search_item_id]
                # Initialize tracking sets if not present
                if "_detail_failed_jobs" not in scrape_info:
                    scrape_info["_detail_failed_jobs"] = set()
                # Only count if not already counted
                if not job_id or job_id not in scrape_info["_detail_failed_jobs"]:
                    if job_id:
                        scrape_info["_detail_failed_jobs"].add(job_id)
                    scrape_info["errors"] = scrape_info.get("errors", 0) + 1
                    logger.warning(f"Detail FAILED for {search_item_id}: job_id={job_id}, errors={scrape_info['errors']}")
                    # Check completion: saved + all errors >= expected
                    if scrape_info["saved"] + scrape_info["errors"] >= scrape_info["expected"]:
                        await self._complete_scrape(search_item_id, scrape_info)
                else:
                    logger.debug(f"Detail failed DUPLICATE skipped for {search_item_id}: job_id={job_id}")

        # When a job is saved, increment counter and check completion
        # Use job_id to deduplicate (same job shouldn't be counted twice)
        elif event_type == "save_complete":
            search_item_id = data.get("search_item_id")
            job_id = data.get("job_id") or data.get("item_id")  # Fallback to item_id
            logger.info(f"[SAVE_COMPLETE] job_id={job_id}, search_item_id={search_item_id}")

            if search_item_id and search_item_id in self._active_scrapes:
                scrape_info = self._active_scrapes[search_item_id]
                # Initialize tracking sets if not present
                if "_saved_jobs" not in scrape_info:
                    scrape_info["_saved_jobs"] = set()
                # Only count if this job hasn't been counted yet (or no job_id to dedupe)
                if not job_id or job_id not in scrape_info["_saved_jobs"]:
                    if job_id:
                        scrape_info["_saved_jobs"].add(job_id)
                    scrape_info["saved"] = scrape_info.get("saved", 0) + 1
                    logger.info(f"[SAVE_COUNTED] {scrape_info['saved']}/{scrape_info['expected']} for scrape {search_item_id[:8]}")

                    # Check if this scrape is complete (saved + errors from any stage >= expected)
                    if scrape_info["saved"] + scrape_info.get("errors", 0) >= scrape_info["expected"]:
                        await self._complete_scrape(search_item_id, scrape_info)
                else:
                    logger.warning(f"[SAVE_DUPLICATE] job_id={job_id} already saved for scrape {search_item_id[:8]}")
            else:
                logger.warning(f"[SAVE_ORPHAN] No active scrape for search_item_id={search_item_id}")

        # Track save errors (save_error fires on each attempt, save_item_failed on final failure)
        # Only count as error when all retries exhausted (save_item_failed)
        elif event_type == "save_error":
            # Log but don't increment errors - this will retry
            search_item_id = data.get("search_item_id")
            job_id = data.get("job_id")
            logger.warning(f"Save error for {job_id} (will retry): {data.get('error', 'unknown')}")

        elif event_type == "save_item_failed":
            # Final failure after all retries exhausted
            search_item_id = data.get("search_item_id")
            job_id = data.get("job_id")
            if search_item_id and search_item_id in self._active_scrapes:
                scrape_info = self._active_scrapes[search_item_id]
                scrape_info["errors"] = scrape_info.get("errors", 0) + 1
                logger.warning(f"Save failed permanently for {job_id}: errors={scrape_info['errors']}")
                # Check completion (saved + errors >= expected)
                if scrape_info["saved"] + scrape_info["errors"] >= scrape_info["expected"]:
                    await self._complete_scrape(search_item_id, scrape_info)

    async def _complete_scrape(self, scrape_id: str, scrape_info: Dict[str, Any]) -> None:
        """Emit scrape_complete event and clean up."""
        logger.info(f"Scrape {scrape_id} complete: {scrape_info['saved']} saved, {scrape_info['errors']} errors")

        # Emit completion event
        if self.broadcast:
            try:
                await self.broadcast({
                    "type": "scrape_complete",
                    "data": {
                        "item_id": scrape_id,
                        "query": scrape_info.get("query", ""),
                        "jobs_found": scrape_info["expected"],
                        "jobs_scraped": scrape_info.get("scraped", 0),
                        "jobs_saved": scrape_info["saved"],
                        "errors": scrape_info["errors"],
                        "started_at": scrape_info.get("started_at"),
                        "completed_at": datetime.utcnow().isoformat()
                    }
                })
            except Exception as e:
                logger.debug(f"Broadcast scrape_complete error: {e}")

        # Remove from active scrapes
        if scrape_id in self._active_scrapes:
            del self._active_scrapes[scrape_id]

    def set_broadcast_callback(self, callback: Callable) -> None:
        """Set the broadcast callback."""
        self.broadcast = callback

    def set_mongodb(self, mongodb: MongoDB) -> None:
        """Set MongoDB connection."""
        self.save_stage.set_mongodb(mongodb)

    async def start(self) -> None:
        """Start the pipeline (all stages)."""
        if self._running:
            return

        logger.info("Starting pipeline...")
        self._running = True
        self._paused = False
        self._start_time = datetime.utcnow()

        # Start all stages
        await self.search_stage.start()
        await self.details_stage.start()
        await self.save_stage.start()

        # Start stats broadcasting
        self._stats_interval_task = asyncio.create_task(self._stats_broadcaster())

        await self._broadcast_wrapper({
            "type": "pipeline_started",
            "data": {
                "search_workers": self.search_stage.num_workers,
                "detail_workers": self.details_stage.num_workers,
                "save_workers": self.save_stage.num_workers
            }
        })

        logger.info("Pipeline started")

    async def stop(self) -> None:
        """Stop the pipeline gracefully."""
        if not self._running:
            return

        logger.info("Stopping pipeline...")
        self._running = False

        # Stop stats broadcaster
        if self._stats_interval_task:
            self._stats_interval_task.cancel()
            try:
                await self._stats_interval_task
            except asyncio.CancelledError:
                pass

        # Stop all stages
        await self.search_stage.stop()
        await self.details_stage.stop()
        await self.save_stage.stop()

        await self._broadcast_wrapper({
            "type": "pipeline_stopped",
            "data": {"timestamp": datetime.utcnow().isoformat()}
        })

        logger.info("Pipeline stopped")

    def pause(self) -> None:
        """Pause all stages."""
        self._paused = True
        self.search_stage.pause()
        self.details_stage.pause()
        self.save_stage.pause()
        logger.info("Pipeline paused")

    def resume(self) -> None:
        """Resume all stages."""
        self._paused = False
        self.search_stage.resume()
        self.details_stage.resume()
        self.save_stage.resume()
        logger.info("Pipeline resumed")

    async def add_search(
        self,
        query: str,
        limit: int = 20,
        filters: Optional[Dict[str, Any]] = None,
        source: str = "dice"
    ) -> QueueItem:
        """
        Add a search request to the pipeline.

        Args:
            query: Search query
            limit: Maximum jobs to find
            filters: Search filters
            source: Job source (dice, linkedin, indeed, glassdoor, ziprecruiter)

        Returns:
            The created queue item
        """
        return await self.search_stage.add_search(query, limit, filters, source)

    def get_item(self, item_id: str) -> Optional[QueueItem]:
        """Get an item from any stage by ID."""
        # Check all stages
        item = self.search_stage.get_item(item_id)
        if item:
            return item

        item = self.details_stage.get_item(item_id)
        if item:
            return item

        item = self.save_stage.get_item(item_id)
        if item:
            return item

        return None

    async def cancel_item(self, item_id: str) -> bool:
        """Cancel an item in any stage."""
        # Try each stage
        if await self.search_stage.cancel_item(item_id):
            return True
        if await self.details_stage.cancel_item(item_id):
            return True
        if await self.save_stage.cancel_item(item_id):
            return True
        return False

    async def cancel_scrape(self, scrape_id: str) -> Dict[str, Any]:
        """
        Cancel a specific scrape and all its associated items.

        Args:
            scrape_id: The search item ID of the scrape to cancel

        Returns:
            Dict with cancellation results
        """
        if scrape_id not in self._active_scrapes:
            return {"success": False, "error": "Scrape not found"}

        scrape_info = self._active_scrapes[scrape_id]

        # Cancel items in all stages
        cancelled = {
            "search": await self.search_stage.cancel_items_by_search_id(scrape_id),
            "details": await self.details_stage.cancel_items_by_search_id(scrape_id),
            "save": await self.save_stage.cancel_items_by_search_id(scrape_id)
        }

        total_cancelled = sum(cancelled.values())
        logger.info(f"Cancelled scrape {scrape_id}: {total_cancelled} items cancelled")

        # Remove from active scrapes
        del self._active_scrapes[scrape_id]

        # Broadcast scrape_stopped event
        if self.broadcast:
            try:
                await self.broadcast({
                    "type": "scrape_stopped",
                    "data": {
                        "item_id": scrape_id,
                        "query": scrape_info.get("query", ""),
                        "cancelled_items": cancelled,
                        "total_cancelled": total_cancelled,
                        "message": f"Scrape '{scrape_info.get('query', '')}' stopped",
                        "timestamp": datetime.utcnow().isoformat()
                    }
                })
            except Exception as e:
                logger.debug(f"Broadcast error: {e}")

        return {
            "success": True,
            "scrape_id": scrape_id,
            "query": scrape_info.get("query", ""),
            "cancelled_items": cancelled,
            "total_cancelled": total_cancelled
        }

    def get_oldest_active_scrape(self) -> Optional[str]:
        """
        Get the ID of the oldest active scrape (by started_at).

        Returns:
            scrape_id or None if no active scrapes
        """
        if not self._active_scrapes:
            return None

        # Find oldest by started_at
        oldest_id = None
        oldest_time = None

        for scrape_id, info in self._active_scrapes.items():
            started_at = info.get("started_at")
            if started_at:
                if oldest_time is None or started_at < oldest_time:
                    oldest_time = started_at
                    oldest_id = scrape_id

        # If no started_at found, just return the first one
        if oldest_id is None and self._active_scrapes:
            oldest_id = next(iter(self._active_scrapes))

        return oldest_id

    async def retry_item(self, item_id: str) -> bool:
        """Retry a failed item in any stage."""
        # Try each stage
        if await self.search_stage.retry_item(item_id):
            return True
        if await self.details_stage.retry_item(item_id):
            return True
        if await self.save_stage.retry_item(item_id):
            return True
        return False

    def get_status(self) -> Dict[str, Any]:
        """Get full pipeline status."""
        return {
            "running": self._running,
            "paused": self._paused,
            "uptime_seconds": (datetime.utcnow() - self._start_time).total_seconds() if self._start_time else 0,
            "stages": {
                "search": self.search_stage.get_status(),
                "details": self.details_stage.get_status(),
                "save": self.save_stage.get_status()
            },
            "totals": self._get_totals()
        }

    def get_stats(self) -> Dict[str, Any]:
        """Get pipeline statistics."""
        search_stats = self.search_stage.get_stats()
        details_stats = self.details_stage.get_stats()
        save_stats = self.save_stage.get_stats()

        uptime = (datetime.utcnow() - self._start_time).total_seconds() if self._start_time else 0

        return {
            "uptime_seconds": uptime,
            "search": search_stats,
            "details": details_stats,
            "save": save_stats,
            "throughput": {
                "jobs_per_minute": (save_stats["total_completed"] / (uptime / 60)) if uptime > 0 else 0,
                "searches_completed": search_stats["total_completed"],
                "details_fetched": details_stats["total_completed"],
                "jobs_saved": save_stats["total_completed"]
            },
            "errors": {
                "search_errors": search_stats["total_failed"],
                "detail_errors": details_stats["total_failed"],
                "save_errors": save_stats["total_failed"],
                "total_retries": (
                    search_stats["total_retries"] +
                    details_stats["total_retries"] +
                    save_stats["total_retries"]
                )
            }
        }

    def get_queues(self) -> Dict[str, Any]:
        """Get all queue contents."""
        return {
            "search": {
                "queue": [item.to_event_dict() for item in self.search_stage.get_queue_items()],
                "processing": [item.to_event_dict() for item in self.search_stage.get_processing_items()]
            },
            "details": {
                "queue": [item.to_event_dict() for item in self.details_stage.get_queue_items()],
                "processing": [item.to_event_dict() for item in self.details_stage.get_processing_items()]
            },
            "save": {
                "queue": [item.to_event_dict() for item in self.save_stage.get_queue_items()],
                "processing": [item.to_event_dict() for item in self.save_stage.get_processing_items()]
            }
        }

    def get_activity_feed(self, limit: int = 50) -> List[Dict[str, Any]]:
        """Get recent activity feed (most recent first)."""
        return list(reversed(self._activity_feed[-limit:]))

    def get_failed_items(self) -> Dict[str, List[Dict[str, Any]]]:
        """Get all failed items by stage."""
        return {
            "search": [item.to_event_dict() for item in self.search_stage.get_failed_items()],
            "details": [item.to_event_dict() for item in self.details_stage.get_failed_items()],
            "save": [item.to_event_dict() for item in self.save_stage.get_failed_items()]
        }

    def _get_totals(self) -> Dict[str, int]:
        """Get total counts across all stages."""
        return {
            "total_queued": (
                self.search_stage._stats["total_queued"] +
                self.details_stage._stats["total_queued"] +
                self.save_stage._stats["total_queued"]
            ),
            "total_completed": (
                self.search_stage._stats["total_completed"] +
                self.details_stage._stats["total_completed"] +
                self.save_stage._stats["total_completed"]
            ),
            "total_failed": (
                self.search_stage._stats["total_failed"] +
                self.details_stage._stats["total_failed"] +
                self.save_stage._stats["total_failed"]
            ),
            "currently_processing": (
                len(self.search_stage._processing) +
                len(self.details_stage._processing) +
                len(self.save_stage._processing)
            ),
            "currently_queued": (
                self.search_stage._queue.qsize() +
                self.details_stage._queue.qsize() +
                self.save_stage._queue.qsize()
            )
        }

    def clear_completed(self) -> Dict[str, int]:
        """Clear completed items from all stages."""
        return {
            "search": self.search_stage.clear_completed(),
            "details": self.details_stage.clear_completed(),
            "save": self.save_stage.clear_completed()
        }

    async def _stats_broadcaster(self) -> None:
        """Periodically broadcast pipeline stats."""
        while self._running:
            try:
                await asyncio.sleep(2)  # Broadcast every 2 seconds

                if self._running:
                    await self._broadcast_wrapper({
                        "type": "pipeline_stats",
                        "data": {
                            "stats": self.get_stats(),
                            "queues": {
                                "search": self.search_stage._queue.qsize(),
                                "details": self.details_stage._queue.qsize(),
                                "save": self.save_stage._queue.qsize()
                            },
                            "workers": {
                                "search": list(self.search_stage._worker_status.values()),
                                "details": list(self.details_stage._worker_status.values()),
                                "save": list(self.save_stage._worker_status.values())
                            }
                        }
                    })

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.debug(f"Stats broadcast error: {e}")
