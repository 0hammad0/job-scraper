"""
Details stage for the pipeline.
Fetches full job details from job summaries using browser automation.
Supports multiple job sources with source-specific browser clients.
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
    - Fetches full details using source-specific browser automation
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

        # Browser clients per source
        self._browser_clients: Dict[str, Any] = {}
        self._browser_lock = asyncio.Lock()
        self._selector_config = SelectorConfig()
        self._fetch_count = 0

    async def _get_browser_client(self, source: str, force_new: bool = False):
        """Get or create browser client for a source."""
        async with self._browser_lock:
            # If force_new, cleanup existing client first
            if force_new and source in self._browser_clients:
                try:
                    old_client = self._browser_clients.pop(source)
                    if source == "dice":
                        await old_client.__aexit__(None, None, None)
                    else:
                        await old_client._cleanup()
                    self.logger.info(f"Cleaned up old browser for {source}")
                except Exception as e:
                    self.logger.error(f"Error cleaning up old browser for {source}: {e}")

            if source in self._browser_clients:
                return self._browser_clients[source]

            # Create browser client based on source
            client = None

            if source == "dice":
                from scraper.dice_browser import DiceBrowserClient, AdaptiveRateLimiter
                client = DiceBrowserClient(
                    headless=self.headless,
                    proxy_manager=self.proxy_manager,
                    selector_config=self._selector_config,
                    rate_limiter=AdaptiveRateLimiter(base_delay=2.0, min_delay=1.0, max_delay=30.0),
                    preferred_browser="playwright"
                )
            elif source == "linkedin":
                from scraper.linkedin_browser import LinkedInBrowserClient
                client = LinkedInBrowserClient(
                    headless=self.headless,
                    proxy_manager=self.proxy_manager,
                )
            elif source == "indeed":
                from scraper.indeed_browser import IndeedBrowserClient
                client = IndeedBrowserClient(
                    headless=self.headless,
                    proxy_manager=self.proxy_manager,
                )
            elif source == "glassdoor":
                from scraper.glassdoor_browser import GlassdoorBrowserClient
                client = GlassdoorBrowserClient(
                    headless=self.headless,
                    proxy_manager=self.proxy_manager,
                )
            elif source == "ziprecruiter":
                from scraper.ziprecruiter_browser import ZipRecruiterBrowserClient
                client = ZipRecruiterBrowserClient(
                    headless=self.headless,
                    proxy_manager=self.proxy_manager,
                )

            if client:
                # Initialize the browser with timeout
                try:
                    if source == "dice":
                        await asyncio.wait_for(client.__aenter__(), timeout=30.0)
                    else:
                        await asyncio.wait_for(client._initialize_browser(), timeout=30.0)
                    self._browser_clients[source] = client
                    self.logger.info(f"Browser initialized for {source}")
                except asyncio.TimeoutError:
                    self.logger.error(f"Timeout initializing browser for {source}")
                    return None
                except Exception as e:
                    self.logger.error(f"Error initializing browser for {source}: {e}")
                    return None

            return client

    async def _cleanup_browser(self, client: Any, source: str) -> None:
        """Cleanup a browser client in the background."""
        try:
            if source == "dice":
                await asyncio.wait_for(client.__aexit__(None, None, None), timeout=10.0)
            else:
                await asyncio.wait_for(client._cleanup(), timeout=10.0)
            self.logger.info(f"Background cleanup complete for {source}")
        except Exception as e:
            self.logger.debug(f"Background cleanup error for {source}: {e}")

    async def start(self) -> None:
        """Start the stage."""
        self.logger.info("Details stage starting (Multi-source browser mode)")
        # Start workers - browsers will be initialized on-demand
        await super().start()

    async def stop(self) -> None:
        """Stop the stage and cleanup all browsers."""
        # Stop workers first
        await super().stop()

        # Cleanup all browser clients
        for source, client in list(self._browser_clients.items()):
            try:
                if source == "dice":
                    await client.__aexit__(None, None, None)
                else:
                    await client._cleanup()
                self.logger.info(f"Browser cleanup complete for {source}")
            except Exception as e:
                self.logger.error(f"Browser cleanup error for {source}: {e}")

        self._browser_clients.clear()
        self.logger.info(f"Details stage stopped. Total fetches: {self._fetch_count}")

    def _extract_skills(self, description: str) -> List[str]:
        """Extract skills from job description using keyword matching."""
        if not description:
            return []

        skill_keywords = [
            "Python", "JavaScript", "TypeScript", "Java", "C++", "C#", "Go", "Rust",
            "React", "Angular", "Vue", "Node.js", "Django", "Flask", "FastAPI",
            "SQL", "PostgreSQL", "MySQL", "MongoDB", "Redis", "Elasticsearch",
            "AWS", "Azure", "GCP", "Docker", "Kubernetes", "Terraform",
            "Git", "CI/CD", "Jenkins", "GitHub Actions",
            "Machine Learning", "AI", "Deep Learning", "TensorFlow", "PyTorch",
            "REST", "GraphQL", "API", "Microservices",
        ]

        description_lower = description.lower()
        found_skills = []

        for skill in skill_keywords:
            if skill.lower() in description_lower:
                found_skills.append(skill)

        return found_skills[:10]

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
        source = item.data.get("source", "dice")

        self._fetch_count += 1
        self.logger.info(f"[{job_id_short}] #{self._fetch_count} Fetching: {title} at {company} (source: {source})")

        await self._emit_event("detail_fetch_start", {
            "item_id": item.id,
            "job_id": job_id,
            "title": title,
            "company": company,
            "source": source
        })

        search_item_id = item.data.get("search_item_id")

        # Get browser client for this source
        browser_client = await self._get_browser_client(source)

        if not browser_client:
            self.logger.error(f"No browser client available for source: {source}")
            # Return basic data without description
            return self._create_basic_result(item, job_id, title, company, detail_url, source, search_item_id)

        # Create JobSummary object for browser client
        job_summary = JobSummary(
            id=job_id,
            title=title,
            company_name=company,
            detail_url=detail_url,
            location=JobLocation(display=item.data.get("location")) if item.data.get("location") else JobLocation(),
            salary=JobSalary(display=item.data.get("salary")) if item.data.get("salary") else None,
            posted_date=item.data.get("posted_date"),
            source=source
        )

        # Fetch details using browser (with timeout - no retry to avoid blocking other jobs)
        fetch_success = False
        fetch_error = None
        job_detail = None

        try:
            self.logger.info(f"[{job_id_short}] Fetching URL via browser...")
            job_detail = await asyncio.wait_for(
                browser_client.fetch_job_detail(job_summary),
                timeout=60.0  # Reduced timeout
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
            self.logger.error(f"[{job_id_short}] TIMEOUT after 60s - skipping job")
            fetch_error = "Request timeout after 60s"
            # Remove stale browser so next job creates a fresh one
            if source in self._browser_clients:
                try:
                    del self._browser_clients[source]
                    self.logger.info(f"Removed stale browser for {source} - will recreate for next job")
                except Exception:
                    pass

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
        item.metadata["source"] = source

        # Emit events
        if fetch_success and job_detail:
            # Use job_detail values which may have been re-extracted from detail page
            # (e.g., LinkedIn masks title/company on search but shows them on detail page)
            detail_title = job_detail.title or title
            detail_company = job_detail.company_name or company
            detail_location = job_detail.location.display if job_detail.location else item.data.get("location")
            detail_salary = job_detail.salary.display if job_detail.salary else item.data.get("salary")

            await self._emit_event("detail_fetch_complete", {
                "item_id": item.id,
                "job_id": job_id,
                "title": detail_title,
                "search_item_id": search_item_id,
                "source": source,
                "has_description": item.metadata["has_description"],
                "skills_count": item.metadata["skills_count"],
                "result": {
                    "id": job_id,
                    "title": detail_title,
                    "company_name": detail_company,
                    "location": detail_location,
                    "salary": detail_salary,
                    "detail_url": detail_url,
                    "description": getattr(job_detail, 'description', None),
                    "skills": getattr(job_detail, 'skills', None) or [],
                    "is_remote": getattr(job_detail, 'is_remote', None),
                    "employment_type": getattr(job_detail, 'employment_type', None),
                    "posted_date": job_detail.posted_date or item.data.get("posted_date"),
                    "source": source
                }
            })
        else:
            await self._emit_event("details_item_failed", {
                "item_id": item.id,
                "job_id": job_id,
                "search_item_id": search_item_id,
                "source": source,
                "error": fetch_error or "Unknown error",
                "timestamp": datetime.utcnow().isoformat()
            })
            await self._emit_event("detail_fetch_complete", {
                "item_id": item.id,
                "job_id": job_id,
                "title": title,
                "search_item_id": search_item_id,
                "source": source,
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
                "search_item_id": search_item_id,
                "search_query": item.data.get("search_query"),
                "source": source
            }
        else:
            return self._create_basic_result(item, job_id, title, company, detail_url, source, search_item_id)

    def _create_basic_result(
        self,
        item: QueueItem,
        job_id: str,
        title: str,
        company: str,
        detail_url: str,
        source: str,
        search_item_id: Optional[str]
    ) -> Dict[str, Any]:
        """Create basic result when detail fetch fails."""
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
            "search_item_id": search_item_id,
            "search_query": item.data.get("search_query"),
            "source": source
        }
