"""
Dice.com job source implementation.
Wraps the existing DiceBrowserClient for use with the source abstraction layer.
"""

from typing import Any, Callable, Dict, List, Optional

from .base import JobSource, SourceConfig, SourceType, FilterConfig
from . import SourceRegistry
from scraper.dice_browser import DiceBrowserClient, AdaptiveRateLimiter
from scraper.proxy_manager import ProxyManager
from scraper.selector_finder import SelectorConfig
from scraper.schema import JobSummary, JobDetail


@SourceRegistry.register
class DiceSource(JobSource):
    """
    Dice.com job source using browser automation.

    This is a wrapper around the existing DiceBrowserClient that
    implements the JobSource interface.
    """

    name = "dice"
    display_name = "Dice.com"
    source_type = SourceType.DICE

    def __init__(
        self,
        headless: bool = True,
        proxy_config: Optional[Dict[str, Any]] = None,
        broadcast_callback: Optional[Callable] = None
    ):
        """Initialize the Dice source."""
        super().__init__(headless, proxy_config, broadcast_callback)

        # Create proxy manager if config provided
        self.proxy_manager = None
        if proxy_config and proxy_config.get("enabled"):
            self.proxy_manager = ProxyManager(enabled=True)
            if proxy_config.get("proxies"):
                for proxy in proxy_config["proxies"]:
                    self.proxy_manager.add_proxy(proxy)

        # Browser client (created on initialize)
        self._browser_client: Optional[DiceBrowserClient] = None
        self._selector_config = SelectorConfig()
        self._rate_limiter = AdaptiveRateLimiter(
            base_delay=1.0,
            min_delay=0.5,
            max_delay=30.0
        )

    async def initialize(self) -> None:
        """Initialize the browser client."""
        if self._browser_client:
            return

        self._browser_client = DiceBrowserClient(
            headless=self.headless,
            proxy_manager=self.proxy_manager,
            selector_config=self._selector_config,
            rate_limiter=self._rate_limiter,
            preferred_browser="playwright"
        )
        await self._browser_client.__aenter__()

        await self.emit_event("source_initialized", {
            "message": f"{self.display_name} browser initialized"
        })

    async def cleanup(self) -> None:
        """Clean up the browser client."""
        if self._browser_client:
            await self._browser_client.__aexit__(None, None, None)
            self._browser_client = None

    async def search_jobs(
        self,
        query: str,
        limit: int = 20,
        filters: Optional[Dict[str, Any]] = None,
        progress_callback: Optional[Callable] = None,
        job_callback: Optional[Callable] = None
    ) -> tuple[List[JobSummary], int]:
        """
        Search for jobs on Dice.com.

        Args:
            query: Job title or keywords to search
            limit: Maximum number of jobs to return
            filters: Search filters (location, workType, etc.)
            progress_callback: Callback for progress updates
            job_callback: Callback for each job discovered

        Returns:
            Tuple of (list of JobSummary, total count available)
        """
        if not self._browser_client:
            raise RuntimeError("DiceSource not initialized. Call initialize() first.")

        # Wrap job callback to add source field
        async def wrapped_job_callback(job: JobSummary, page_num: int):
            # Add source to job
            job_dict = job.model_dump()
            job_dict["source"] = self.name
            job_with_source = JobSummary(**job_dict)
            if job_callback:
                await job_callback(job_with_source, page_num)

        # Run the search
        job_summaries, total_count = await self._browser_client.search_jobs(
            query=query,
            limit=limit,
            filters=filters or {},
            page_size=20,
            progress_callback=progress_callback,
            job_callback=wrapped_job_callback
        )

        # Add source field to all returned jobs
        for job in job_summaries:
            if hasattr(job, '__dict__'):
                job.__dict__['source'] = self.name

        return job_summaries, total_count

    async def fetch_detail(
        self,
        job: JobSummary,
        progress_callback: Optional[Callable] = None
    ) -> Optional[JobDetail]:
        """
        Fetch full details for a Dice.com job.

        Args:
            job: JobSummary to fetch details for
            progress_callback: Callback for progress updates

        Returns:
            JobDetail with full information
        """
        if not self._browser_client:
            raise RuntimeError("DiceSource not initialized. Call initialize() first.")

        job_detail = await self._browser_client.fetch_job_detail(job)

        # Add source field to the result
        if job_detail:
            if hasattr(job_detail, '__dict__'):
                job_detail.__dict__['source'] = self.name

        return job_detail

    @classmethod
    def get_config(cls) -> SourceConfig:
        """Get Dice.com source configuration."""
        return SourceConfig(
            id="dice",
            name="dice",
            display_name="Dice.com",
            description="Tech-focused job board specializing in IT and engineering roles",
            icon="Dice",
            color="#e53935",  # Dice red
            requires_browser=True,
            max_results=100,
            rate_limit_delay=1.0,
            supported_filters=[
                FilterConfig(
                    name="location",
                    display_name="Location",
                    type="text",
                    default=""
                ),
                FilterConfig(
                    name="radius",
                    display_name="Radius (miles)",
                    type="select",
                    options=[
                        {"value": "10", "label": "10 miles"},
                        {"value": "25", "label": "25 miles"},
                        {"value": "50", "label": "50 miles"},
                        {"value": "100", "label": "100 miles"},
                    ],
                    default="25"
                ),
                FilterConfig(
                    name="workType",
                    display_name="Work Type",
                    type="select",
                    options=[
                        {"value": "any", "label": "Any"},
                        {"value": "remote", "label": "Remote"},
                        {"value": "hybrid", "label": "Hybrid"},
                        {"value": "onsite", "label": "On-site"},
                    ],
                    default="any"
                ),
                FilterConfig(
                    name="employmentTypes",
                    display_name="Employment Type",
                    type="multiselect",
                    options=[
                        {"value": "fulltime", "label": "Full-time"},
                        {"value": "contract", "label": "Contract"},
                        {"value": "parttime", "label": "Part-time"},
                        {"value": "thirdparty", "label": "Third Party"},
                    ],
                    default=[]
                ),
                FilterConfig(
                    name="postedDate",
                    display_name="Posted Date",
                    type="select",
                    options=[
                        {"value": "any", "label": "Any time"},
                        {"value": "24h", "label": "Past 24 hours"},
                        {"value": "3d", "label": "Past 3 days"},
                        {"value": "7d", "label": "Past week"},
                        {"value": "30d", "label": "Past month"},
                    ],
                    default="any"
                ),
                FilterConfig(
                    name="minSalary",
                    display_name="Min Salary",
                    type="range",
                    min_value=0,
                    max_value=500000,
                    default=0
                ),
                FilterConfig(
                    name="maxSalary",
                    display_name="Max Salary",
                    type="range",
                    min_value=0,
                    max_value=500000,
                    default=0
                ),
            ]
        )
