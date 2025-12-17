"""
Browser-based job source implementations using Playwright.
Provides LinkedIn, Indeed, Glassdoor, and ZipRecruiter sources.
"""

import asyncio
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from .base import JobSource, SourceConfig, SourceType, FilterConfig
from . import SourceRegistry
from scraper.schema import JobSummary, JobDetail


class PlaywrightJobSource(JobSource):
    """
    Base class for Playwright-based job sources.

    Uses browser automation for reliable scraping with stealth mode.
    """

    # Override in subclasses
    browser_client_class = None
    name: str = ""
    display_name: str = ""
    source_type: SourceType = SourceType.LINKEDIN

    def __init__(
        self,
        headless: bool = True,
        proxy_config: Optional[Dict[str, Any]] = None,
        broadcast_callback: Optional[Callable] = None
    ):
        """Initialize the Playwright-based source."""
        super().__init__(headless, proxy_config, broadcast_callback)
        self._browser_client = None

    async def initialize(self) -> None:
        """Initialize the browser client."""
        if self.browser_client_class is None:
            raise NotImplementedError("browser_client_class must be set in subclass")

        # Create browser client
        from scraper.proxy_manager import ProxyManager

        proxy_manager = None
        if self.proxy_config and self.proxy_config.get("enabled"):
            # Create proxy manager if proxies are configured
            proxies = self.proxy_config.get("proxies", [])
            if proxies:
                proxy_manager = ProxyManager(proxies=proxies)

        self._browser_client = self.browser_client_class(
            headless=self.headless,
            proxy_manager=proxy_manager,
        )

        # Initialize browser
        await self._browser_client._initialize_browser()
        self._initialized = True

        await self.emit_event("source_initialized", {
            "message": f"{self.display_name} browser ready"
        })

    async def cleanup(self) -> None:
        """Clean up browser resources."""
        if self._browser_client:
            await self._browser_client._cleanup()
            self._browser_client = None
        self._initialized = False

    async def search_jobs(
        self,
        query: str,
        limit: int = 20,
        filters: Optional[Dict[str, Any]] = None,
        progress_callback: Optional[Callable] = None,
        job_callback: Optional[Callable] = None
    ) -> tuple[List[JobSummary], int]:
        """
        Search for jobs using Playwright browser automation.

        Args:
            query: Job title or keywords to search
            limit: Maximum number of jobs to return
            filters: Search filters
            progress_callback: Callback for progress updates
            job_callback: Callback for each job discovered

        Returns:
            Tuple of (list of JobSummary, total count)
        """
        if not self._browser_client:
            raise RuntimeError(f"{self.display_name} not initialized")

        return await self._browser_client.search_jobs(
            query=query,
            limit=limit,
            filters=filters,
            progress_callback=progress_callback,
            job_callback=job_callback
        )

    async def fetch_detail(
        self,
        job: JobSummary,
        progress_callback: Optional[Callable] = None
    ) -> Optional[JobDetail]:
        """
        Fetch full details for a job using browser.

        Args:
            job: JobSummary to fetch details for
            progress_callback: Callback for progress updates

        Returns:
            JobDetail with full information
        """
        if not self._browser_client:
            raise RuntimeError(f"{self.display_name} not initialized")

        return await self._browser_client.fetch_job_detail(job, progress_callback)

    @classmethod
    def get_config(cls) -> SourceConfig:
        """Get source configuration - must be overridden by subclasses."""
        raise NotImplementedError("Subclasses must implement get_config()")


# =====================
# LinkedIn Source
# =====================

@SourceRegistry.register
class LinkedInSource(PlaywrightJobSource):
    """LinkedIn job source using Playwright browser automation."""

    name = "linkedin"
    display_name = "LinkedIn"
    source_type = SourceType.LINKEDIN

    @property
    def browser_client_class(self):
        from scraper.linkedin_browser import LinkedInBrowserClient
        return LinkedInBrowserClient

    @classmethod
    def get_config(cls) -> SourceConfig:
        return SourceConfig(
            id="linkedin",
            name="linkedin",
            display_name="LinkedIn",
            description="Professional networking platform with extensive job listings",
            icon="Linkedin",
            color="#0077B5",
            requires_browser=True,
            max_results=100,
            rate_limit_delay=3.0,
            supported_filters=[
                FilterConfig(
                    name="location",
                    display_name="Location",
                    type="text",
                    default=""
                ),
                FilterConfig(
                    name="postedDate",
                    display_name="Posted Date",
                    type="select",
                    options=[
                        {"value": "any", "label": "Any time"},
                        {"value": "24h", "label": "Past 24 hours"},
                        {"value": "7d", "label": "Past week"},
                        {"value": "30d", "label": "Past month"},
                    ],
                    default="any"
                ),
                FilterConfig(
                    name="workType",
                    display_name="Work Type",
                    type="select",
                    options=[
                        {"value": "any", "label": "Any"},
                        {"value": "remote", "label": "Remote"},
                        {"value": "onsite", "label": "On-site"},
                    ],
                    default="any"
                ),
            ]
        )


# =====================
# Indeed Source
# =====================

@SourceRegistry.register
class IndeedSource(PlaywrightJobSource):
    """Indeed job source using Playwright browser automation."""

    name = "indeed"
    display_name = "Indeed"
    source_type = SourceType.INDEED

    @property
    def browser_client_class(self):
        from scraper.indeed_browser import IndeedBrowserClient
        return IndeedBrowserClient

    @classmethod
    def get_config(cls) -> SourceConfig:
        return SourceConfig(
            id="indeed",
            name="indeed",
            display_name="Indeed",
            description="One of the largest job search engines worldwide",
            icon="Search",
            color="#2164f3",
            requires_browser=True,
            max_results=100,
            rate_limit_delay=2.0,
            supported_filters=[
                FilterConfig(
                    name="location",
                    display_name="Location",
                    type="text",
                    default=""
                ),
                FilterConfig(
                    name="country",
                    display_name="Country",
                    type="select",
                    options=[
                        {"value": "USA", "label": "United States"},
                        {"value": "UK", "label": "United Kingdom"},
                        {"value": "Canada", "label": "Canada"},
                        {"value": "Australia", "label": "Australia"},
                        {"value": "Germany", "label": "Germany"},
                    ],
                    default="USA"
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
                    name="workType",
                    display_name="Work Type",
                    type="select",
                    options=[
                        {"value": "any", "label": "Any"},
                        {"value": "remote", "label": "Remote"},
                    ],
                    default="any"
                ),
            ]
        )


# =====================
# Glassdoor Source
# =====================

@SourceRegistry.register
class GlassdoorSource(PlaywrightJobSource):
    """Glassdoor job source using Playwright browser automation."""

    name = "glassdoor"
    display_name = "Glassdoor"
    source_type = SourceType.GLASSDOOR

    @property
    def browser_client_class(self):
        from scraper.glassdoor_browser import GlassdoorBrowserClient
        return GlassdoorBrowserClient

    @classmethod
    def get_config(cls) -> SourceConfig:
        return SourceConfig(
            id="glassdoor",
            name="glassdoor",
            display_name="Glassdoor",
            description="Job listings with company reviews and salary data",
            icon="Building",
            color="#0caa41",
            requires_browser=True,
            max_results=100,
            rate_limit_delay=2.5,
            supported_filters=[
                FilterConfig(
                    name="location",
                    display_name="Location",
                    type="text",
                    default=""
                ),
                FilterConfig(
                    name="postedDate",
                    display_name="Posted Date",
                    type="select",
                    options=[
                        {"value": "any", "label": "Any time"},
                        {"value": "24h", "label": "Past 24 hours"},
                        {"value": "7d", "label": "Past week"},
                        {"value": "30d", "label": "Past month"},
                    ],
                    default="any"
                ),
                FilterConfig(
                    name="workType",
                    display_name="Work Type",
                    type="select",
                    options=[
                        {"value": "any", "label": "Any"},
                        {"value": "remote", "label": "Remote"},
                    ],
                    default="any"
                ),
            ]
        )


# =====================
# ZipRecruiter Source
# =====================

@SourceRegistry.register
class ZipRecruiterSource(PlaywrightJobSource):
    """ZipRecruiter job source using Playwright browser automation."""

    name = "ziprecruiter"
    display_name = "ZipRecruiter"
    source_type = SourceType.ZIPRECRUITER

    @property
    def browser_client_class(self):
        from scraper.ziprecruiter_browser import ZipRecruiterBrowserClient
        return ZipRecruiterBrowserClient

    @classmethod
    def get_config(cls) -> SourceConfig:
        return SourceConfig(
            id="ziprecruiter",
            name="ziprecruiter",
            display_name="ZipRecruiter",
            description="AI-powered job matching platform (US/Canada)",
            icon="Zap",
            color="#5b9c45",
            requires_browser=True,
            max_results=100,
            rate_limit_delay=2.0,
            supported_filters=[
                FilterConfig(
                    name="location",
                    display_name="Location",
                    type="text",
                    default=""
                ),
                FilterConfig(
                    name="postedDate",
                    display_name="Posted Date",
                    type="select",
                    options=[
                        {"value": "any", "label": "Any time"},
                        {"value": "24h", "label": "Past 24 hours"},
                        {"value": "7d", "label": "Past week"},
                        {"value": "30d", "label": "Past month"},
                    ],
                    default="any"
                ),
                FilterConfig(
                    name="workType",
                    display_name="Work Type",
                    type="select",
                    options=[
                        {"value": "any", "label": "Any"},
                        {"value": "remote", "label": "Remote"},
                    ],
                    default="any"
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
            ]
        )
