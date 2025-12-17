"""
Search stage for the pipeline.
Handles search requests and produces job summaries.
Supports multiple job sources (Dice, LinkedIn, Indeed, etc.).
"""

import asyncio
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from core.logger import get_logger
from scraper.dice_browser import DiceBrowserClient, AdaptiveRateLimiter
from scraper.proxy_manager import ProxyManager
from scraper.selector_finder import SelectorConfig
from scraper.schema import JobSummary
from sources import SourceRegistry, JobSource

from .base import BaseStage, QueueItem


logger = get_logger("search_stage")


class SearchStage(BaseStage):
    """
    Search stage that processes search requests.

    - Receives search requests (query, limit, filters, source)
    - Uses appropriate source implementation (Dice, LinkedIn, Indeed, etc.)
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

        # Source instances cache (keyed by source name)
        self._sources: Dict[str, JobSource] = {}

        # Legacy: Browser client for Dice (created per search)
        self._browser_client: Optional[DiceBrowserClient] = None
        self._selector_config = SelectorConfig()
        self._rate_limiter = AdaptiveRateLimiter(
            base_delay=1.0,
            min_delay=0.5,
            max_delay=30.0
        )

    async def _get_source(self, source_name: str) -> Optional[JobSource]:
        """Get or create a source instance."""
        # Check cache
        if source_name in self._sources:
            source = self._sources[source_name]
            if source._initialized:
                return source

        # Get source class from registry
        source_class = SourceRegistry.get(source_name)
        if not source_class:
            self.logger.error(f"Unknown source: {source_name}")
            return None

        # Create proxy config
        proxy_config = None
        if self.proxy_manager and self.proxy_manager.enabled:
            proxy_config = {
                "enabled": True,
                "proxies": [p.url for p in self.proxy_manager._proxies] if hasattr(self.proxy_manager, '_proxies') else []
            }

        # Create instance
        source = source_class(
            headless=self.headless,
            proxy_config=proxy_config,
            broadcast_callback=self._emit_event
        )

        # Initialize
        try:
            await source.initialize()
            self._sources[source_name] = source
            return source
        except Exception as e:
            self.logger.error(f"Failed to initialize source {source_name}: {e}")
            return None

    async def stop(self) -> None:
        """Stop the stage and cleanup all sources."""
        await super().stop()

        # Cleanup all source instances
        for source_name, source in list(self._sources.items()):
            try:
                if source._initialized:
                    await source.cleanup()
            except Exception as e:
                self.logger.error(f"Error cleaning up source {source_name}: {e}")
        self._sources.clear()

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
        source_name = item.data.get("source", "dice")

        self.logger.info(f"Searching for '{query}' on {source_name} (limit={limit})")

        await self._emit_event("search_progress", {
            "item_id": item.id,
            "source": source_name,
            "message": f"Initializing {source_name} for '{query}'...",
            "phase": "init"
        })

        job_summaries: List[JobSummary] = []

        # Use source abstraction for non-Dice sources or if source is explicitly specified
        if source_name != "dice" or SourceRegistry.get(source_name):
            # Get or create source instance
            source = await self._get_source(source_name)
            if not source:
                # Fallback to Dice if source not found
                self.logger.warning(f"Source {source_name} not available, falling back to Dice")
                source_name = "dice"
                source = await self._get_source("dice")

            if source:
                await self._emit_event("search_progress", {
                    "item_id": item.id,
                    "source": source_name,
                    "message": f"{source.display_name} ready, starting search...",
                    "phase": "browser_ready"
                })

                # Progress callback for real-time updates
                async def on_job_discovered(job: JobSummary, page_num: int):
                    job_summaries.append(job)
                    await self._emit_event("search_job_found", {
                        "item_id": item.id,
                        "source": source_name,
                        "job": {
                            "id": job.id,
                            "title": job.title,
                            "company": job.company_name,
                            "location": job.location.display if job.location else None,
                            "detail_url": job.detail_url,
                            "source": source_name
                        },
                        "page": page_num,
                        "total_found": len(job_summaries)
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
                            "search_query": query,
                            "source": source_name,
                            # Store full description for JobSpy sources
                            "_full_description": getattr(job, '_full_description', '')
                        }
                        await self._next_stage.add_item(
                            data=job_data,
                            metadata={"source_item_id": item.id, "source_stage": self.name, "source": source_name}
                        )

                # Progress callback
                async def progress_callback(stage, current, total, message):
                    await self._emit_event("search_progress", {
                        "item_id": item.id,
                        "source": source_name,
                        "stage": stage,
                        "current": current,
                        "total": total,
                        "message": message,
                        "phase": "searching"
                    })

                try:
                    # Run the search using source abstraction
                    job_summaries, total_count = await source.search_jobs(
                        query=query,
                        limit=limit,
                        filters=filters,
                        progress_callback=progress_callback,
                        job_callback=on_job_discovered
                    )

                    self.logger.info(f"Search complete on {source_name}: found {len(job_summaries)} jobs")

                    # Update item metadata
                    item.metadata["total_found"] = len(job_summaries)
                    item.metadata["total_available"] = total_count
                    item.metadata["source"] = source_name

                    await self._emit_event("search_progress", {
                        "item_id": item.id,
                        "source": source_name,
                        "message": f"Search complete: {len(job_summaries)} jobs found",
                        "phase": "complete",
                        "jobs_found": len(job_summaries),
                        "total_available": total_count,
                        "query": query,
                        "filters": filters
                    })
                except Exception as e:
                    self.logger.error(f"Search error on {source_name}: {e}")
                    await self._emit_event("search_error", {
                        "item_id": item.id,
                        "source": source_name,
                        "error": str(e)
                    })
                    raise

                return None

        # Fallback: Legacy Dice browser client (for backwards compatibility)
        self._browser_client = DiceBrowserClient(
            headless=self.headless,
            proxy_manager=self.proxy_manager,
            selector_config=self._selector_config,
            rate_limiter=self._rate_limiter,
            preferred_browser="playwright"
        )

        try:
            async with self._browser_client:
                await self._emit_event("search_progress", {
                    "item_id": item.id,
                    "source": "dice",
                    "message": "Browser ready, starting search...",
                    "phase": "browser_ready"
                })

                # Progress callback for real-time updates
                async def on_job_discovered_legacy(job: JobSummary, page_num: int):
                    await self._emit_event("search_job_found", {
                        "item_id": item.id,
                        "source": "dice",
                        "job": {
                            "id": job.id,
                            "title": job.title,
                            "company": job.company_name,
                            "location": job.location.display if job.location else None,
                            "detail_url": job.detail_url,
                            "source": "dice"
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
                            "search_query": query,
                            "source": "dice"
                        }
                        await self._next_stage.add_item(
                            data=job_data,
                            metadata={"source_item_id": item.id, "source_stage": self.name, "source": "dice"}
                        )

                # Progress callback
                async def progress_callback_legacy(stage, current, total, message):
                    await self._emit_event("search_progress", {
                        "item_id": item.id,
                        "source": "dice",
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
                    progress_callback=progress_callback_legacy,
                    job_callback=on_job_discovered_legacy
                )

                self.logger.info(f"Search complete: found {len(job_summaries)} jobs (total available: {total_count})")

                # Update item metadata
                item.metadata["total_found"] = len(job_summaries)
                item.metadata["total_available"] = total_count
                item.metadata["source"] = "dice"

                await self._emit_event("search_progress", {
                    "item_id": item.id,
                    "source": "dice",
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
        filters: Optional[Dict[str, Any]] = None,
        source: str = "dice"
    ) -> QueueItem:
        """
        Add a search request to the queue.

        Args:
            query: Search query
            limit: Maximum jobs to find
            filters: Search filters
            source: Job source (dice, linkedin, indeed, glassdoor, ziprecruiter)

        Returns:
            The created queue item
        """
        return await self.add_item(
            data={
                "query": query,
                "limit": limit,
                "filters": filters or {},
                "source": source
            },
            metadata={"query": query, "limit": limit, "source": source}
        )
