"""
Search stage for the pipeline.
Handles search requests and produces job summaries.
"""

import asyncio
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from core.logger import get_logger
from scraper.dice_browser import DiceBrowserClient, AdaptiveRateLimiter
from scraper.proxy_manager import ProxyManager
from scraper.selector_finder import SelectorConfig
from scraper.schema import JobSummary

from .base import BaseStage, QueueItem


logger = get_logger("search_stage")


class SearchStage(BaseStage):
    """
    Search stage that processes search requests.

    - Receives search requests (query, limit, filters)
    - Uses browser automation to search Dice.com
    - Outputs job summaries to the details stage
    """

    def __init__(
        self,
        proxy_manager: Optional[ProxyManager] = None,
        headless: bool = True,
        broadcast_callback: Optional[Callable] = None
    ):
        """
        Initialize the search stage.

        Args:
            proxy_manager: Optional proxy manager for rotation
            headless: Run browser in headless mode
            broadcast_callback: Callback for broadcasting events
        """
        # Search stage uses 1 worker (browser automation is sequential)
        super().__init__(
            name="search",
            num_workers=1,
            max_retries=2,
            broadcast_callback=broadcast_callback
        )

        self.proxy_manager = proxy_manager
        self.headless = headless

        # Browser client (created per search)
        self._browser_client: Optional[DiceBrowserClient] = None
        self._selector_config = SelectorConfig()
        self._rate_limiter = AdaptiveRateLimiter(
            base_delay=1.0,
            min_delay=0.5,
            max_delay=30.0
        )

    async def process(self, item: QueueItem) -> List[Dict[str, Any]]:
        """
        Process a search request.

        Args:
            item: Queue item containing search parameters

        Returns:
            List of job summary dicts to forward to details stage
        """
        query = item.data.get("query", "")
        limit = item.data.get("limit", 20)
        filters = item.data.get("filters", {})

        self.logger.info(f"Searching for '{query}' (limit={limit})")

        await self._emit_event("search_progress", {
            "item_id": item.id,
            "message": f"Initializing browser for '{query}'...",
            "phase": "init"
        })

        # Create browser client
        self._browser_client = DiceBrowserClient(
            headless=self.headless,
            proxy_manager=self.proxy_manager,
            selector_config=self._selector_config,
            rate_limiter=self._rate_limiter,
            preferred_browser="playwright"
        )

        job_summaries: List[JobSummary] = []

        try:
            async with self._browser_client:
                await self._emit_event("search_progress", {
                    "item_id": item.id,
                    "message": "Browser ready, starting search...",
                    "phase": "browser_ready"
                })

                # Progress callback for real-time updates
                async def on_job_discovered(job: JobSummary, page_num: int):
                    await self._emit_event("search_job_found", {
                        "item_id": item.id,
                        "job": {
                            "id": job.id,
                            "title": job.title,
                            "company": job.company_name,
                            "location": job.location.display if job.location else None,
                            "detail_url": job.detail_url
                        },
                        "page": page_num,
                        "total_found": len(job_summaries) + 1
                    })

                    # Forward to next stage immediately (streaming)
                    if self._next_stage:
                        job_data = {
                            "job_id": job.id,
                            "title": job.title,
                            "company": job.company_name,
                            "location": job.location.display if job.location else None,
                            "salary": job.salary.display if job.salary else None,
                            "detail_url": job.detail_url,
                            "posted_date": job.posted_date,
                            "search_item_id": item.id,
                            "search_query": query
                        }
                        await self._next_stage.add_item(
                            data=job_data,
                            metadata={"source_item_id": item.id, "source_stage": self.name}
                        )

                # Progress callback
                async def progress_callback(stage, current, total, message):
                    await self._emit_event("search_progress", {
                        "item_id": item.id,
                        "stage": stage,
                        "current": current,
                        "total": total,
                        "message": message,
                        "phase": "searching"
                    })

                # Run the search
                job_summaries, total_count = await self._browser_client.search_jobs(
                    query=query,
                    limit=limit,
                    filters=filters,
                    page_size=20,
                    progress_callback=progress_callback,
                    job_callback=on_job_discovered
                )

                self.logger.info(f"Search complete: found {len(job_summaries)} jobs (total available: {total_count})")

                # Update item metadata
                item.metadata["total_found"] = len(job_summaries)
                item.metadata["total_available"] = total_count

                await self._emit_event("search_progress", {
                    "item_id": item.id,
                    "message": f"Search complete: {len(job_summaries)} jobs found",
                    "phase": "complete",
                    "jobs_found": len(job_summaries),
                    "total_available": total_count,
                    "query": query,
                    "filters": filters
                })

        finally:
            self._browser_client = None

        # Return None as we have already streamed items to the next stage
        return None

    async def add_search(
        self,
        query: str,
        limit: int = 20,
        filters: Optional[Dict[str, Any]] = None
    ) -> QueueItem:
        """
        Add a search request to the queue.

        Args:
            query: Search query
            limit: Maximum jobs to find
            filters: Search filters

        Returns:
            The created queue item
        """
        return await self.add_item(
            data={
                "query": query,
                "limit": limit,
                "filters": filters or {}
            },
            metadata={"query": query, "limit": limit}
        )
