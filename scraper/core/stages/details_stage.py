"""
Details stage for the pipeline.
Fetches full job details from job summaries using browser automation.
"""

import asyncio
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from core.logger import get_logger
from scraper.dice_browser import DiceBrowserClient, AdaptiveRateLimiter
from scraper.proxy_manager import ProxyManager
from scraper.selector_finder import SelectorConfig
from scraper.schema import JobSummary, JobDetail, JobLocation, JobSalary

from .base import BaseStage, QueueItem


logger = get_logger("details_stage")


class DetailsStage(BaseStage):
    """
    Details stage that fetches full job details.

    - Receives job summaries from search stage
    - Fetches full details using browser automation
    - Outputs job details to the save stage
    - Uses Playwright for reliable fetching (bypasses bot detection)
    """

    def __init__(
        self,
        num_workers: int = 1,
        proxy_manager: Optional[ProxyManager] = None,
        headless: bool = True,
        broadcast_callback: Optional[Callable] = None
    ):
        """
        Initialize the details stage.

        Args:
            num_workers: Number of parallel workers (default 1 for browser)
            proxy_manager: Optional proxy manager
            headless: Run browser in headless mode
            broadcast_callback: Callback for broadcasting events
        """
        super().__init__(
            name="details",
            num_workers=num_workers,
            max_retries=3,
            broadcast_callback=broadcast_callback
        )

        self.proxy_manager = proxy_manager
        self.headless = headless

        # Shared browser client for all workers
        self._browser_client: Optional[DiceBrowserClient] = None
        self._browser_lock = asyncio.Lock()
        self._selector_config = SelectorConfig()
        self._rate_limiter = AdaptiveRateLimiter(
            base_delay=2.0,
            min_delay=1.0,
            max_delay=30.0
        )
        self._fetch_count = 0

    async def start(self) -> None:
        """Start the stage and initialize browser."""
        self.logger.info("Details stage starting (Browser mode for Dice.com compatibility)")

        # Initialize browser before starting workers
        self._browser_client = DiceBrowserClient(
            headless=self.headless,
            proxy_manager=self.proxy_manager,
            selector_config=self._selector_config,
            rate_limiter=self._rate_limiter,
            preferred_browser="playwright"
        )

        # Initialize browser
        await self._browser_client.__aenter__()
        self.logger.info("Browser initialized for details stage")

        # Start workers
        await super().start()

    async def stop(self) -> None:
        """Stop the stage and cleanup browser."""
        # Stop workers first
        await super().stop()

        # Cleanup browser
        if self._browser_client:
            try:
                await self._browser_client.__aexit__(None, None, None)
            except Exception as e:
                self.logger.error(f"Browser cleanup error: {e}")
            finally:
                self._browser_client = None

        self.logger.info(f"Details stage stopped. Total fetches: {self._fetch_count}")

    async def process(self, item: QueueItem) -> Dict[str, Any]:
        """
        Process a job summary and fetch full details.

        Args:
            item: Queue item containing job summary data

        Returns:
            Job detail dict to forward to save stage
        """
        job_id = item.data.get("job_id", "")
        job_id_short = job_id[:8] if job_id else "unknown"
        title = item.data.get("title", "Unknown")
        company = item.data.get("company", "Unknown")
        detail_url = item.data.get("detail_url", "")

        self._fetch_count += 1
        self.logger.info(f"[{job_id_short}] #{self._fetch_count} Fetching: {title} at {company}")

        await self._emit_event("detail_fetch_start", {
            "item_id": item.id,
            "job_id": job_id,
            "title": title,
            "company": company
        })

        # Create a JobSummary object for the browser client
        job_summary = JobSummary(
            id=job_id,
            title=title,
            company_name=company,
            detail_url=detail_url,
            location=JobLocation(display=item.data.get("location")) if item.data.get("location") else JobLocation(),
            salary=JobSalary(display=item.data.get("salary")) if item.data.get("salary") else None,
            posted_date=item.data.get("posted_date")
        )

        # Fetch details using browser
        if not self._browser_client:
            raise RuntimeError("Browser not initialized")

        fetch_success = False
        fetch_error = None
        job_detail = None

        try:
            # Add timeout to prevent hanging (90 seconds max per job)
            self.logger.info(f"[{job_id_short}] Fetching URL via browser...")
            job_detail = await asyncio.wait_for(
                self._browser_client.fetch_job_detail(job_summary),
                timeout=90.0
            )
            if job_detail:
                fetch_success = True
                desc_len = len(job_detail.description) if getattr(job_detail, 'description', None) else 0
                skills_count = len(job_detail.skills) if getattr(job_detail, 'skills', None) else 0
                self.logger.info(f"[{job_id_short}] SUCCESS ({desc_len} chars, {skills_count} skills)")
            else:
                fetch_error = "Browser returned no data"
                self.logger.warning(f"[{job_id_short}] Browser returned no data")
        except asyncio.TimeoutError:
            self.logger.error(f"[{job_id_short}] TIMEOUT after 90s")
            fetch_error = "Request timeout after 90s"
        except Exception as e:
            self.logger.error(f"[{job_id_short}] ERROR: {e}")
            fetch_error = str(e)[:100]

        # Update item metadata
        if fetch_success and job_detail:
            item.metadata["has_description"] = bool(getattr(job_detail, 'description', None))
            item.metadata["description_length"] = len(job_detail.description) if getattr(job_detail, 'description', None) else 0
            item.metadata["skills_count"] = len(job_detail.skills) if getattr(job_detail, 'skills', None) else 0
        else:
            item.metadata["has_description"] = False
            item.metadata["description_length"] = 0
            item.metadata["skills_count"] = 0

        # Get search_item_id for linking back to the originating scrape
        search_item_id = item.data.get("search_item_id")

        # Emit events
        if fetch_success:
            await self._emit_event("detail_fetch_complete", {
                "item_id": item.id,
                "job_id": job_id,
                "title": title,
                "search_item_id": search_item_id,  # Link to originating scrape
                "has_description": item.metadata["has_description"],
                "skills_count": item.metadata["skills_count"],
                "result": {
                    "id": job_id,
                    "title": title,
                    "company_name": company,
                    "location": item.data.get("location"),
                    "salary": item.data.get("salary"),
                    "detail_url": detail_url,
                    "description": getattr(job_detail, 'description', None),
                    "skills": getattr(job_detail, 'skills', None) or [],
                    "is_remote": getattr(job_detail, 'is_remote', None),
                    "posted_date": item.data.get("posted_date")
                }
            })
        else:
            # Emit error event with specific error message
            await self._emit_event("details_item_failed", {
                "item_id": item.id,
                "job_id": job_id,
                "search_item_id": search_item_id,  # Link to originating scrape
                "error": fetch_error or "Unknown error",
                "timestamp": datetime.utcnow().isoformat()
            })
            await self._emit_event("detail_fetch_complete", {
                "item_id": item.id,
                "job_id": job_id,
                "title": title,
                "search_item_id": search_item_id,  # Link to originating scrape
                "has_description": False,
                "skills_count": 0,
                "result": None
            })

        self.logger.info(f"[{job_id_short}] DONE - forwarding to save stage")

        # Return job detail as dict for save stage
        if fetch_success and job_detail:
            return {
                "job_id": job_detail.id,
                "title": job_detail.title,
                "company": job_detail.company_name,
                "location": job_detail.location.display if job_detail.location else None,
                "salary": job_detail.salary.display if job_detail.salary else None,
                "description": getattr(job_detail, 'description', None) or "No description available",
                "skills": getattr(job_detail, 'skills', None) or [],
                "detail_url": job_detail.detail_url,
                "posted_date": job_detail.posted_date,
                "employment_type": getattr(job_detail, 'employment_type', None),
                "is_remote": getattr(job_detail, 'is_remote', None),
                "raw_data": job_detail.to_dict() if hasattr(job_detail, 'to_dict') else {},
                "search_item_id": item.data.get("search_item_id"),
                "search_query": item.data.get("search_query")
            }
        else:
            # Return basic data from job summary
            return {
                "job_id": job_id,
                "title": title,
                "company": company,
                "location": item.data.get("location"),
                "salary": item.data.get("salary"),
                "description": "No description available",
                "skills": [],
                "detail_url": detail_url,
                "posted_date": item.data.get("posted_date"),
                "employment_type": None,
                "is_remote": None,
                "raw_data": item.data,
                "search_item_id": item.data.get("search_item_id"),
                "search_query": item.data.get("search_query")
            }
