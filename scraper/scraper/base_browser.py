"""
Base browser client for Playwright-based job scraping.
Provides shared functionality for all job source browser clients.
"""

import asyncio
import random
from abc import ABC, abstractmethod
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple

from core.logger import get_logger
from .proxy_manager import ProxyManager
from .schema import JobDetail, JobSummary


class AdaptiveRateLimiter:
    """
    Adaptive rate limiter that adjusts delay based on response patterns.

    Features:
    - Exponential backoff on errors
    - Gradual reduction on success
    - Random jitter for human-like behavior
    """

    def __init__(self, base_delay: float = 2.0, min_delay: float = 1.0, max_delay: float = 60.0):
        self.base_delay = base_delay
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.current_delay = base_delay
        self.consecutive_errors = 0
        self.total_waits = 0
        self.total_wait_time = 0.0

    async def wait(self) -> float:
        """Wait with current delay plus random jitter."""
        jitter = random.uniform(0.5, 1.5)
        actual_delay = self.current_delay * jitter
        await asyncio.sleep(actual_delay)
        self.total_waits += 1
        self.total_wait_time += actual_delay
        return actual_delay

    def on_success(self) -> None:
        """Report successful request - gradually reduce delay."""
        self.consecutive_errors = 0
        self.current_delay = max(self.min_delay, self.current_delay * 0.9)

    def on_error(self) -> None:
        """Report failed request - exponential backoff."""
        self.consecutive_errors += 1
        self.current_delay = min(self.max_delay, self.current_delay * 2)

    def reset(self) -> None:
        """Reset to base delay."""
        self.current_delay = self.base_delay
        self.consecutive_errors = 0


class BaseBrowserClient(ABC):
    """
    Abstract base class for browser-based job scrapers.

    Provides:
    - Playwright browser initialization with stealth mode
    - Proxy support
    - Rate limiting
    - Common extraction utilities
    """

    # Override these in subclasses
    BASE_URL: str = ""
    SOURCE_NAME: str = ""
    PAGE_SIZE: int = 20  # Jobs per page - override in subclasses

    BROWSER_ENGINES = ['chromium', 'firefox', 'webkit']

    USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    ]

    def __init__(
        self,
        headless: bool = True,
        proxy_manager: Optional[ProxyManager] = None,
        rate_limiter: Optional[AdaptiveRateLimiter] = None,
    ):
        self.logger = get_logger(f"{self.SOURCE_NAME}_browser")
        self.headless = headless
        self.proxy_manager = proxy_manager
        self.rate_limiter = rate_limiter or AdaptiveRateLimiter()

        # Browser state
        self._playwright = None
        self._browser = None
        self._context = None
        self._current_engine = None

        # Statistics
        self._stats = {
            "pages_loaded": 0,
            "jobs_extracted": 0,
            "errors": 0,
        }

    async def __aenter__(self):
        """Async context manager entry - initialize browser."""
        await self._initialize_browser()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit - cleanup browser."""
        await self._cleanup()

    async def _initialize_browser(self) -> None:
        """Initialize Playwright browser with stealth mode."""
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            raise ImportError("Playwright not installed. Run: pip install playwright && playwright install")

        self._playwright = await async_playwright().start()

        # Try browser engines in order
        for engine in self.BROWSER_ENGINES:
            try:
                browser_type = getattr(self._playwright, engine)

                launch_args = {
                    'headless': self.headless,
                    'args': [
                        '--disable-blink-features=AutomationControlled',
                        '--disable-dev-shm-usage',
                        '--no-sandbox',
                        '--disable-setuid-sandbox',
                        '--disable-gpu',
                        '--disable-web-security',
                    ]
                }

                self._browser = await browser_type.launch(**launch_args)
                self._current_engine = engine
                self.logger.info(f"Playwright initialized with {engine}")
                break

            except Exception as e:
                self.logger.warning(f"Failed to launch {engine}: {e}")
                continue

        if not self._browser:
            if self._playwright:
                await self._playwright.stop()
                self._playwright = None
            raise RuntimeError("Failed to launch any Playwright browser engine")

        # Create browser context with stealth settings
        await self._create_context()

    async def _create_context(self) -> None:
        """Create browser context with stealth settings."""
        proxy_config = None
        if self.proxy_manager:
            proxy = await self.proxy_manager.get_next_proxy()
            if proxy:
                proxy_config = self.proxy_manager.get_proxy_for_playwright(proxy)

        context_options = {
            'user_agent': random.choice(self.USER_AGENTS),
            'viewport': {'width': 1920, 'height': 1080},
            'java_script_enabled': True,
            'ignore_https_errors': True,
            'locale': 'en-US',
            'timezone_id': 'America/New_York',
        }

        if proxy_config:
            context_options['proxy'] = proxy_config

        self._context = await self._browser.new_context(**context_options)

        # Add stealth scripts
        await self._context.add_init_script('''
            // Override navigator.webdriver
            Object.defineProperty(navigator, 'webdriver', {
                get: () => undefined,
            });

            // Override navigator.plugins
            Object.defineProperty(navigator, 'plugins', {
                get: () => [1, 2, 3, 4, 5],
            });

            // Override navigator.languages
            Object.defineProperty(navigator, 'languages', {
                get: () => ['en-US', 'en'],
            });

            // Override chrome property
            window.chrome = {
                runtime: {},
            };

            // Override permissions
            const originalQuery = window.navigator.permissions.query;
            window.navigator.permissions.query = (parameters) => (
                parameters.name === 'notifications' ?
                    Promise.resolve({ state: Notification.permission }) :
                    originalQuery(parameters)
            );
        ''')

    async def _cleanup(self) -> None:
        """Clean up browser resources."""
        if self._context:
            try:
                await self._context.close()
            except Exception:
                pass
            self._context = None

        if self._browser:
            try:
                await self._browser.close()
            except Exception:
                pass
            self._browser = None

        if self._playwright:
            try:
                await self._playwright.stop()
            except Exception:
                pass
            self._playwright = None

        self.logger.info("Browser cleanup complete")

    async def _new_page(self) -> Any:
        """Create a new page in the browser context."""
        if not self._context:
            raise RuntimeError("Browser context not initialized")
        return await self._context.new_page()

    async def _safe_goto(self, page: Any, url: str, timeout: int = 30000) -> bool:
        """
        Safely navigate to a URL with error handling.

        Returns:
            True if navigation succeeded, False otherwise
        """
        try:
            await page.goto(url, wait_until='domcontentloaded', timeout=timeout)
            self._stats["pages_loaded"] += 1
            return True
        except Exception as e:
            self.logger.error(f"Navigation failed for {url}: {e}")
            self._stats["errors"] += 1
            return False

    async def _wait_for_content(self, page: Any, selector: str, timeout: int = 10000) -> bool:
        """Wait for a selector to appear on the page."""
        try:
            await page.wait_for_selector(selector, timeout=timeout)
            return True
        except Exception:
            return False

    async def _extract_text(self, element: Any, default: str = "") -> str:
        """Safely extract text content from an element."""
        try:
            text = await element.text_content()
            return text.strip() if text else default
        except Exception:
            return default

    async def _extract_attribute(self, element: Any, attr: str, default: str = "") -> str:
        """Safely extract an attribute from an element."""
        try:
            value = await element.get_attribute(attr)
            return value.strip() if value else default
        except Exception:
            return default

    async def _human_delay(self, min_seconds: float = 0.5, max_seconds: float = 2.0) -> None:
        """Add human-like random delay."""
        delay = random.uniform(min_seconds, max_seconds)
        await asyncio.sleep(delay)

    async def _scroll_page(self, page: Any, scroll_count: int = 3) -> None:
        """Scroll the page to trigger lazy loading."""
        for _ in range(scroll_count):
            await page.evaluate('window.scrollBy(0, window.innerHeight)')
            await self._human_delay(0.3, 0.7)

    def get_stats(self) -> Dict[str, Any]:
        """Get scraping statistics."""
        return {
            **self._stats,
            "rate_limiter": {
                "current_delay": round(self.rate_limiter.current_delay, 2),
                "consecutive_errors": self.rate_limiter.consecutive_errors,
            }
        }

    @abstractmethod
    def _build_search_url(self, query: str, page_num: int, filters: Optional[Dict[str, Any]] = None) -> str:
        """Build the search URL for this source. Must be implemented by subclasses."""
        pass

    @abstractmethod
    async def _extract_jobs_from_page(self, page: Any) -> Tuple[List[JobSummary], int]:
        """Extract jobs from a search results page. Must be implemented by subclasses."""
        pass

    @abstractmethod
    async def _extract_job_detail(self, page: Any, job: JobSummary) -> Optional[JobDetail]:
        """Extract full job details from a job page. Must be implemented by subclasses."""
        pass

    async def search_jobs(
        self,
        query: str,
        limit: int = 20,
        filters: Optional[Dict[str, Any]] = None,
        page_size: Optional[int] = None,
        progress_callback: Optional[Callable] = None,
        job_callback: Optional[Callable] = None
    ) -> Tuple[List[JobSummary], int]:
        """
        Search for jobs on this platform.

        Args:
            query: Job search query
            limit: Maximum number of jobs to return
            filters: Optional search filters
            page_size: Jobs per page (uses class PAGE_SIZE if not provided)
            progress_callback: Optional progress callback
            job_callback: Optional callback called when each job is discovered

        Returns:
            Tuple of (list of JobSummary, total count)
        """
        jobs: List[JobSummary] = []
        total_count = 0
        page_num = 1
        consecutive_empty_pages = 0
        max_empty_pages = 2  # Stop after 2 consecutive empty pages

        # Use class PAGE_SIZE if not provided
        actual_page_size = page_size or self.PAGE_SIZE

        # Calculate max pages, but allow going beyond if we haven't hit limit
        max_pages = max(10, (limit + actual_page_size - 1) // actual_page_size + 2)

        self.logger.info(f"Starting search for '{query}' (limit={limit}, page_size={actual_page_size})")

        while len(jobs) < limit and page_num <= max_pages:
            try:
                if progress_callback:
                    await progress_callback(
                        "searching",
                        len(jobs),
                        limit,
                        f"Searching page {page_num}..."
                    )

                # Rate limit
                await self.rate_limiter.wait()

                # Create page and navigate
                page = await self._new_page()

                try:
                    url = self._build_search_url(query, page_num, filters)
                    self.logger.info(f"Loading page {page_num}: {url}")

                    if not await self._safe_goto(page, url):
                        self.rate_limiter.on_error()
                        # If first page fails to load, cancel immediately
                        if page_num == 1:
                            self.logger.warning("First page failed to load - cancelling search")
                            break
                        consecutive_empty_pages += 1
                        if consecutive_empty_pages >= max_empty_pages:
                            self.logger.warning(f"Stopping after {consecutive_empty_pages} failed page loads")
                            break
                        page_num += 1
                        continue

                    # Wait for content to load
                    await asyncio.sleep(3)
                    await self._scroll_page(page)

                    # Extract jobs from page
                    page_jobs, count = await self._extract_jobs_from_page(page)

                    if count > 0 and total_count == 0:
                        total_count = count

                    if not page_jobs:
                        self.logger.warning(f"No jobs found on page {page_num}")
                        # If first page has no jobs, cancel immediately
                        if page_num == 1:
                            self.logger.info("No jobs found on first page - cancelling search")
                            break
                        consecutive_empty_pages += 1
                        if consecutive_empty_pages >= max_empty_pages:
                            self.logger.info(f"Stopping - no more jobs available after page {page_num}")
                            break
                        page_num += 1
                        continue

                    # Reset empty page counter on success
                    consecutive_empty_pages = 0

                    # Add jobs and emit callbacks
                    jobs_added_this_page = 0
                    for job in page_jobs:
                        if len(jobs) >= limit:
                            break
                        jobs.append(job)
                        jobs_added_this_page += 1
                        self._stats["jobs_extracted"] += 1

                        if job_callback:
                            try:
                                await job_callback(job, page_num)
                            except Exception as cb_err:
                                self.logger.debug(f"Job callback error: {cb_err}")

                    self.rate_limiter.on_success()
                    self.logger.info(f"Page {page_num}: Added {jobs_added_this_page} jobs (total: {len(jobs)}/{limit})")

                    if len(jobs) >= limit:
                        self.logger.info(f"Reached requested limit of {limit} jobs")
                        break

                    page_num += 1

                finally:
                    await page.close()

            except Exception as e:
                self.logger.error(f"Error on page {page_num}: {e}")
                self.rate_limiter.on_error()
                self._stats["errors"] += 1
                # If first page errors, cancel immediately
                if page_num == 1:
                    self.logger.warning("First page error - cancelling search")
                    break
                consecutive_empty_pages += 1
                if consecutive_empty_pages >= max_empty_pages:
                    break
                page_num += 1

        self.logger.info(f"Search complete: found {len(jobs)} jobs (requested: {limit})")
        return jobs[:limit], total_count if total_count > 0 else len(jobs)

    async def fetch_job_detail(
        self,
        job: JobSummary,
        progress_callback: Optional[Callable] = None
    ) -> Optional[JobDetail]:
        """
        Fetch full details for a job.

        Args:
            job: JobSummary to fetch details for
            progress_callback: Optional progress callback

        Returns:
            JobDetail with full information, or None if failed
        """
        if not job.detail_url:
            self.logger.warning(f"No detail URL for job {job.id}")
            return None

        page = None
        try:
            # Create new page with timeout
            page = await asyncio.wait_for(self._new_page(), timeout=10.0)

            # Rate limit (cap the wait time to avoid long hangs)
            current_delay = min(self.rate_limiter.current_delay, 10.0)
            self.logger.debug(f"Rate limit delay: {current_delay:.1f}s")
            await asyncio.sleep(current_delay * random.uniform(0.5, 1.5))

            if not await self._safe_goto(page, job.detail_url):
                self.rate_limiter.on_error()
                return None

            await asyncio.sleep(2)
            await self._scroll_page(page, scroll_count=2)

            # Extract job detail with timeout
            job_detail = await asyncio.wait_for(
                self._extract_job_detail(page, job),
                timeout=60.0
            )

            if job_detail:
                self.rate_limiter.on_success()
            else:
                self.rate_limiter.on_error()

            return job_detail

        except asyncio.TimeoutError:
            self.logger.error(f"Timeout fetching job detail for {job.id}")
            self.rate_limiter.on_error()
            return None

        except Exception as e:
            self.logger.error(f"Error fetching job detail: {e}")
            self.rate_limiter.on_error()
            return None

        finally:
            if page:
                try:
                    await page.close()
                except Exception:
                    pass
