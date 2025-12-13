"""
Orchestrator for coordinating the complete scraping workflow.
Manages search, detail fetching, and database storage with progress callbacks.
Uses browser-based scraping with Playwright/Selenium fallback.
"""

import asyncio
import time
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from config.settings import Settings
from core.logger import get_logger
from core.queue import AsyncTaskQueue
from db.mongo import MongoDB

from .dice_browser import DiceBrowserClient, AdaptiveRateLimiter
from .proxy_manager import ProxyManager
from .selector_finder import SelectorConfig
from .schema import JobDetail, JobSummary, ScrapeResult, ScrapeStats


class Orchestrator:
    """
    Coordinates the complete scraping workflow.

    Three-phase process:
    1. Search: Fetch job summaries using browser automation
    2. Details: Fetch full job details concurrently
    3. Save: Bulk upsert to MongoDB
    """

    def __init__(
        self,
        settings: Settings,
        mongodb: Optional[MongoDB] = None,
        proxy_manager: Optional[ProxyManager] = None,
        headless: bool = True
    ):
        """
        Initialize orchestrator with dependencies.

        Args:
            settings: Application settings
            mongodb: MongoDB connection (optional)
            proxy_manager: Proxy manager for rotation (optional)
            headless: Run browser in headless mode
        """
        self.settings = settings
        self.db = mongodb
        self.proxy_manager = proxy_manager
        self.headless = headless
        self.logger = get_logger("orchestrator")

        # Initialize components
        self.selector_config = SelectorConfig()
        self.rate_limiter = AdaptiveRateLimiter(
            base_delay=settings.rate_limit_period / settings.rate_limit_requests if settings.rate_limit_requests > 0 else 1.0,
            min_delay=0.5,
            max_delay=30.0
        )

        # Browser client (created per scrape run)
        self._browser_client: Optional[DiceBrowserClient] = None

        # State tracking
        self._stop_requested = False
        self._is_running = False
        self._event_callback: Optional[Callable] = None

    async def run(
        self,
        query: str,
        limit: int = 20,
        filters: Optional[Dict[str, Any]] = None,
        fetch_details: bool = True,
        progress_callback: Optional[Callable] = None,
        stats_callback: Optional[Callable] = None,
        event_callback: Optional[Callable] = None
    ) -> ScrapeResult:
        """
        Execute complete scraping workflow.

        Args:
            query: Job search query
            limit: Maximum jobs to scrape
            filters: Search filters (location, workType, employmentTypes, salary, postedDate)
            fetch_details: Whether to fetch full job details
            progress_callback: Callback for progress updates
            stats_callback: Callback for statistics updates
            event_callback: Callback for detailed event streaming (for UI)

        Returns:
            ScrapeResult with operation statistics
        """
        self._is_running = True
        self._stop_requested = False
        self._event_callback = event_callback

        start_time = time.time()
        started_at = datetime.utcnow()
        errors = 0
        jobs_saved = 0
        job_summaries: List[JobSummary] = []
        job_details: List[JobDetail] = []

        self.logger.info(f"Starting scrape: query='{query}', limit={limit}, fetch_details={fetch_details}, filters={filters}")

        # Emit scrape started event
        await self._emit_event("scrape_started", {
            "query": query,
            "limit": limit,
            "fetch_details": fetch_details,
            "filters": filters or {},
            "timestamp": datetime.utcnow().isoformat()
        })

        try:
            # Emit browser initialization event
            await self._emit_event("stage_start", {
                "stage": "browser_init",
                "message": "Initializing browser...",
                "timestamp": datetime.utcnow().isoformat()
            })

            # Initialize browser client
            self._browser_client = DiceBrowserClient(
                headless=self.headless,
                proxy_manager=self.proxy_manager,
                selector_config=self.selector_config,
                rate_limiter=self.rate_limiter,
                preferred_browser="playwright"
            )

            async with self._browser_client:
                browser_stats = self._browser_client.stats()
                await self._emit_event("browser_ready", {
                    "engine": browser_stats.get("browser_engine", "unknown"),
                    "using_playwright": browser_stats.get("using_playwright", False),
                    "timestamp": datetime.utcnow().isoformat()
                })

                # Phase 1: Search for jobs using browser
                search_start = time.time()
                await self._emit_event("stage_start", {
                    "stage": "search",
                    "message": f"Searching for '{query}'...",
                    "timestamp": datetime.utcnow().isoformat()
                })

                if progress_callback:
                    await progress_callback(
                        stage="searching",
                        current=0,
                        total=limit,
                        message=f"Searching for '{query}'..."
                    )

                self.logger.info("Phase 1: Searching for jobs via browser...")

                # Enhanced search with job discovery callback
                async def on_job_discovered(job: JobSummary, page_num: int):
                    await self._emit_event("job_discovered", {
                        "job": {
                            "id": job.id,
                            "title": job.title,
                            "company": job.company_name,
                            "location": job.location.display if job.location else None,
                            "salary": job.salary.display if job.salary else None,
                            "detail_url": job.detail_url
                        },
                        "page": page_num,
                        "timestamp": datetime.utcnow().isoformat()
                    })

                job_summaries, total_count = await self._browser_client.search_jobs(
                    query=query,
                    limit=limit,
                    filters=filters,
                    page_size=self.settings.page_size,
                    progress_callback=progress_callback,
                    job_callback=on_job_discovered
                )

                search_duration = time.time() - search_start
                await self._emit_event("stage_complete", {
                    "stage": "search",
                    "jobs_found": len(job_summaries),
                    "total_available": total_count,
                    "duration_seconds": round(search_duration, 2),
                    "timestamp": datetime.utcnow().isoformat()
                })

                if not job_summaries:
                    self.logger.warning("No jobs found")
                    await self._emit_event("scrape_complete", {
                        "status": "no_results",
                        "message": "No jobs found matching your search",
                        "timestamp": datetime.utcnow().isoformat()
                    })
                    return ScrapeResult(
                        total_found=0,
                        jobs_scraped=0,
                        jobs_saved=0,
                        errors=0,
                        duration_seconds=time.time() - start_time,
                        query=query,
                        started_at=started_at,
                        completed_at=datetime.utcnow()
                    )

                self.logger.info(f"Found {len(job_summaries)} jobs (total available: {total_count})")

                if self._stop_requested:
                    self.logger.info("Scraping stopped by user")
                    return self._build_result(query, started_at, start_time, len(job_summaries), 0, 0, 0)

                # Phase 1.5: Queue stage - jobs are queued for processing
                await self._emit_event("stage_start", {
                    "stage": "queue",
                    "jobs_queued": len(job_summaries),
                    "message": f"Queuing {len(job_summaries)} jobs for detail fetching...",
                    "timestamp": datetime.utcnow().isoformat()
                })

                if progress_callback:
                    await progress_callback(
                        stage="queue",
                        current=len(job_summaries),
                        total=len(job_summaries),
                        message=f"Queued {len(job_summaries)} jobs"
                    )

                # Brief pause to show queue stage animation
                await asyncio.sleep(0.5)

                await self._emit_event("stage_complete", {
                    "stage": "queue",
                    "jobs_queued": len(job_summaries),
                    "timestamp": datetime.utcnow().isoformat()
                })

                # Phase 2: Fetch details (if enabled)
                if fetch_details:
                    details_start = time.time()
                    await self._emit_event("stage_start", {
                        "stage": "fetch_details",
                        "total_jobs": len(job_summaries),
                        "message": "Fetching job details...",
                        "timestamp": datetime.utcnow().isoformat()
                    })

                    if progress_callback:
                        await progress_callback(
                            stage="fetching_details",
                            current=0,
                            total=len(job_summaries),
                            message="Fetching job details..."
                        )

                    self.logger.info("Phase 2: Fetching job details via browser...")

                    queue: AsyncTaskQueue[JobSummary] = AsyncTaskQueue()
                    await queue.put_many(job_summaries)

                    # Track results
                    results: List[Optional[JobDetail]] = []

                    # Create worker pool (use fewer concurrent workers for browser automation)
                    num_workers = min(self.settings.concurrent_requests, 3)  # Browser automation is heavy
                    workers = [
                        asyncio.create_task(
                            self._detail_worker(
                                queue, results, progress_callback, stats_callback,
                                len(job_summaries), start_time
                            )
                        )
                        for _ in range(num_workers)
                    ]

                    # Wait for all tasks to complete
                    await queue.join()

                    # Cancel workers
                    for worker in workers:
                        worker.cancel()

                    # Collect successful results
                    job_details = [j for j in results if j is not None]
                    errors = len(job_summaries) - len(job_details)

                    details_duration = time.time() - details_start
                    await self._emit_event("stage_complete", {
                        "stage": "fetch_details",
                        "jobs_processed": len(job_details),
                        "errors": errors,
                        "duration_seconds": round(details_duration, 2),
                        "avg_time_per_job": round(details_duration / len(job_summaries), 2) if job_summaries else 0,
                        "timestamp": datetime.utcnow().isoformat()
                    })

                    self.logger.info(f"Fetched {len(job_details)} job details ({errors} errors)")

                else:
                    await self._emit_event("stage_skipped", {
                        "stage": "fetch_details",
                        "reason": "Fetch details disabled",
                        "timestamp": datetime.utcnow().isoformat()
                    })
                    # Convert summaries to details without fetching
                    job_details = [
                        JobDetail(**summary.model_dump(), description="Summary only - details not fetched")
                        for summary in job_summaries
                    ]

            if self._stop_requested:
                self.logger.info("Scraping stopped by user")
                return self._build_result(query, started_at, start_time, len(job_summaries), len(job_details), 0, errors)

            # Phase 3: Save to database (if MongoDB is available)
            if self.db is not None:
                save_start = time.time()
                await self._emit_event("stage_start", {
                    "stage": "save",
                    "total_jobs": len(job_details),
                    "message": "Saving to database...",
                    "timestamp": datetime.utcnow().isoformat()
                })

                if progress_callback:
                    await progress_callback(
                        stage="saving",
                        current=0,
                        total=len(job_details),
                        message="Saving to database..."
                    )

                self.logger.info("Phase 3: Saving to MongoDB...")

                # Convert to dictionaries for MongoDB
                job_dicts = [job.to_dict() for job in job_details]
                jobs_saved = await self.db.upsert_many(job_dicts)

                save_duration = time.time() - save_start
                await self._emit_event("stage_complete", {
                    "stage": "save",
                    "jobs_saved": jobs_saved,
                    "duration_seconds": round(save_duration, 2),
                    "timestamp": datetime.utcnow().isoformat()
                })
            else:
                await self._emit_event("stage_skipped", {
                    "stage": "save",
                    "reason": "MongoDB not configured",
                    "timestamp": datetime.utcnow().isoformat()
                })
                self.logger.warning("MongoDB not configured, skipping save phase")
                jobs_saved = 0

            duration = time.time() - start_time

            # Final progress update
            if progress_callback:
                await progress_callback(
                    stage="complete",
                    current=len(job_details),
                    total=len(job_summaries),
                    message=f"Complete! Scraped {len(job_details)} jobs in {duration:.1f}s"
                )

            result = ScrapeResult(
                total_found=total_count if total_count > 0 else len(job_summaries),
                jobs_scraped=len(job_details),
                jobs_saved=jobs_saved,
                errors=errors,
                duration_seconds=duration,
                query=query,
                started_at=started_at,
                completed_at=datetime.utcnow()
            )

            # Emit final completion event with full details and job data
            jobs_for_event = []
            for job in job_details:
                jobs_for_event.append({
                    "id": job.id,
                    "title": job.title,
                    "company_name": job.company_name,
                    "location": job.location.display if job.location else None,
                    "salary": job.salary.display if job.salary else None,
                    "description": job.description[:500] if job.description else None,
                    "skills": job.skills[:10] if job.skills else [],
                    "detail_url": job.detail_url,
                    "posted_date": job.posted_date,
                    "employment_type": job.employment_type,
                    "is_remote": job.is_remote
                })

            await self._emit_event("scrape_complete", {
                "status": "success",
                "result": {
                    "total_found": result.total_found,
                    "jobs_scraped": result.jobs_scraped,
                    "jobs_saved": result.jobs_saved,
                    "errors": result.errors,
                    "duration_seconds": round(result.duration_seconds, 2)
                },
                "jobs": jobs_for_event,
                "timestamp": datetime.utcnow().isoformat()
            })

            self.logger.info(
                f"Scrape complete: {result.jobs_scraped} scraped, "
                f"{result.jobs_saved} saved, {result.errors} errors, "
                f"{result.duration_seconds:.2f}s"
            )

            return result

        except Exception as e:
            self.logger.error(f"Orchestrator error: {e}", exc_info=True)
            duration = time.time() - start_time

            await self._emit_event("scrape_error", {
                "error": str(e),
                "duration_seconds": round(duration, 2),
                "timestamp": datetime.utcnow().isoformat()
            })

            return ScrapeResult(
                total_found=len(job_summaries),
                jobs_scraped=len(job_details),
                jobs_saved=jobs_saved,
                errors=errors + 1,
                duration_seconds=duration,
                query=query,
                started_at=started_at,
                completed_at=datetime.utcnow()
            )
        finally:
            self._is_running = False
            self._browser_client = None
            self._event_callback = None

    async def _emit_event(self, event_type: str, data: Dict[str, Any]) -> None:
        """Emit an event to the event callback if configured."""
        if self._event_callback:
            try:
                await self._event_callback(event_type, data)
            except Exception as e:
                self.logger.debug(f"Event callback error: {e}")

    async def _detail_worker(
        self,
        queue: AsyncTaskQueue,
        results: List[Optional[JobDetail]],
        progress_callback: Optional[Callable],
        stats_callback: Optional[Callable],
        total: int,
        start_time: float
    ) -> None:
        """
        Worker coroutine that processes jobs from the queue.

        Args:
            queue: Queue of JobSummary objects to process
            results: Shared list to store results
            progress_callback: Optional progress callback
            stats_callback: Optional stats callback
            total: Total number of jobs
            start_time: Start timestamp for stats
        """
        while not self._stop_requested:
            try:
                job_summary = await asyncio.wait_for(queue.get(), timeout=0.5)

                job_start = time.time()
                await self._emit_event("job_fetch_start", {
                    "job_id": job_summary.id,
                    "title": job_summary.title,
                    "company": job_summary.company_name,
                    "position": len(results) + 1,
                    "total": total,
                    "timestamp": datetime.utcnow().isoformat()
                })

                try:
                    # Fetch job details via browser
                    detail = await self._browser_client.fetch_job_detail(job_summary)
                    results.append(detail)

                    job_duration = time.time() - job_start

                    # Emit job fetched event with the full detail
                    await self._emit_event("job_fetched", {
                        "job": {
                            "id": detail.id,
                            "title": detail.title,
                            "company": detail.company_name,
                            "company_name": detail.company_name,
                            "location": detail.location.display if detail.location else None,
                            "salary": detail.salary.display if detail.salary else None,
                            "description": detail.description or "",
                            "description_length": len(detail.description) if detail.description else 0,
                            "skills_count": len(detail.skills) if detail.skills else 0,
                            "skills": detail.skills[:10] if detail.skills else [],
                            "detail_url": detail.detail_url
                        },
                        "position": len(results),
                        "total": total,
                        "duration_seconds": round(job_duration, 2),
                        "timestamp": datetime.utcnow().isoformat()
                    })

                    # Update progress
                    current = len(results)
                    if progress_callback:
                        await progress_callback(
                            stage="fetching_details",
                            current=current,
                            total=total,
                            message=f"Fetched: {job_summary.title[:50]}..."
                        )

                    # Update stats
                    if stats_callback:
                        elapsed = time.time() - start_time
                        errors = sum(1 for r in results if r is None)
                        successes = current - errors
                        await stats_callback(
                            ScrapeStats(
                                jobs_found=total,
                                jobs_scraped=successes,
                                jobs_saved=0,
                                errors=errors,
                                elapsed_seconds=elapsed,
                                requests_per_second=current / elapsed if elapsed > 0 else 0,
                                success_rate=(successes / current * 100) if current > 0 else 0,
                                queue_size=queue.size()
                            )
                        )

                except Exception as e:
                    self.logger.error(f"Detail fetch error: {e}")
                    results.append(None)

                    await self._emit_event("job_fetch_error", {
                        "job_id": job_summary.id,
                        "title": job_summary.title,
                        "error": str(e),
                        "position": len(results),
                        "total": total,
                        "timestamp": datetime.utcnow().isoformat()
                    })

                finally:
                    queue.task_done()

            except asyncio.TimeoutError:
                # No items in queue, continue waiting
                continue
            except asyncio.CancelledError:
                break

    def _build_result(
        self,
        query: str,
        started_at: datetime,
        start_time: float,
        found: int,
        scraped: int,
        saved: int,
        errors: int
    ) -> ScrapeResult:
        """Build a ScrapeResult object."""
        return ScrapeResult(
            total_found=found,
            jobs_scraped=scraped,
            jobs_saved=saved,
            errors=errors,
            duration_seconds=time.time() - start_time,
            query=query,
            started_at=started_at,
            completed_at=datetime.utcnow()
        )

    def stop(self) -> None:
        """Request the orchestrator to stop gracefully."""
        self.logger.info("Stop requested")
        self._stop_requested = True

    def is_running(self) -> bool:
        """Check if orchestrator is currently running."""
        return self._is_running

    def get_scraped_jobs(self) -> List[JobDetail]:
        """Get list of scraped jobs (for CLI output)."""
        return getattr(self, '_last_scraped_jobs', [])

    def stats(self) -> dict:
        """Get orchestrator statistics."""
        return {
            "is_running": self._is_running,
            "browser_stats": self._browser_client.stats() if self._browser_client else None,
            "rate_limiter": self.rate_limiter.stats(),
            "selector_config": self.selector_config.stats()
        }
