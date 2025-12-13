"""
Browser-based scraper for Dice.com with Playwright primary and Selenium fallback.
Handles JavaScript-rendered content with adaptive selector discovery.
"""

import asyncio
import random
import re
import time
import uuid
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import quote_plus, urlencode

from core.logger import get_logger
from .proxy_manager import ProxyManager
from .selector_finder import AdaptiveSelectorFinder, SelectorConfig, validate_job_data
from .schema import JobDetail, JobLocation, JobSalary, JobSummary


class AdaptiveRateLimiter:
    """
    Adaptive rate limiter that adjusts delay based on response patterns.

    Features:
    - Exponential backoff on errors
    - Gradual reduction on success
    - Random jitter for human-like behavior
    """

    def __init__(self, base_delay: float = 3.0, min_delay: float = 1.0, max_delay: float = 60.0):
        """
        Initialize adaptive rate limiter.

        Args:
            base_delay: Starting delay in seconds
            min_delay: Minimum delay
            max_delay: Maximum delay (caps exponential backoff)
        """
        self.base_delay = base_delay
        self.min_delay = min_delay
        self.max_delay = max_delay
        self.current_delay = base_delay
        self.consecutive_errors = 0
        self.total_waits = 0
        self.total_wait_time = 0.0

    async def wait(self) -> float:
        """
        Wait with current delay plus random jitter.

        Returns:
            Actual wait time in seconds
        """
        # Add random jitter (0.5x to 1.5x)
        jitter = random.uniform(0.5, 1.5)
        actual_delay = self.current_delay * jitter

        await asyncio.sleep(actual_delay)

        self.total_waits += 1
        self.total_wait_time += actual_delay

        return actual_delay

    def on_success(self) -> None:
        """Report successful request - gradually reduce delay."""
        self.consecutive_errors = 0
        # Gradually reduce delay on success (10% reduction)
        self.current_delay = max(self.min_delay, self.current_delay * 0.9)

    def on_error(self) -> None:
        """Report failed request - exponential backoff."""
        self.consecutive_errors += 1
        # Exponential backoff (double the delay)
        self.current_delay = min(self.max_delay, self.current_delay * 2)

    def reset(self) -> None:
        """Reset to base delay."""
        self.current_delay = self.base_delay
        self.consecutive_errors = 0

    def stats(self) -> Dict:
        """Get rate limiter statistics."""
        return {
            "current_delay": round(self.current_delay, 2),
            "base_delay": self.base_delay,
            "consecutive_errors": self.consecutive_errors,
            "total_waits": self.total_waits,
            "total_wait_time": round(self.total_wait_time, 2),
            "avg_wait_time": round(self.total_wait_time / self.total_waits, 2) if self.total_waits > 0 else 0
        }


class DiceBrowserClient:
    """
    Browser-based scraper for Dice.com.

    Features:
    - Playwright (primary) with Selenium fallback
    - Multiple browser engine support (Chromium, Firefox, WebKit)
    - Adaptive selector discovery
    - Proxy rotation support
    - Human-like behavior simulation
    """

    BASE_URL = "https://www.dice.com/jobs"
    DETAIL_URL = "https://www.dice.com/job-detail"

    BROWSER_ENGINES = ['chromium', 'firefox', 'webkit']

    USER_AGENTS = [
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64; rv:121.0) Gecko/20100101 Firefox/121.0",
        "Mozilla/5.0 (Macintosh; Intel Mac OS X 10_15_7) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.1 Safari/605.1.15",
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36 Edg/120.0.0.0",
    ]

    def __init__(
        self,
        headless: bool = True,
        proxy_manager: Optional[ProxyManager] = None,
        selector_config: Optional[SelectorConfig] = None,
        rate_limiter: Optional[AdaptiveRateLimiter] = None,
        preferred_browser: str = "playwright"  # or "selenium"
    ):
        """
        Initialize browser client.

        Args:
            headless: Run browser in headless mode
            proxy_manager: Optional proxy manager for rotation
            selector_config: Selector configuration (auto-loaded if not provided)
            rate_limiter: Rate limiter (created with defaults if not provided)
            preferred_browser: Preferred browser automation ("playwright" or "selenium")
        """
        self.logger = get_logger("dice_browser")
        self.headless = headless
        self.proxy_manager = proxy_manager
        self.selector_config = selector_config or SelectorConfig()
        self.selector_finder = AdaptiveSelectorFinder(self.selector_config)
        self.rate_limiter = rate_limiter or AdaptiveRateLimiter()
        self.preferred_browser = preferred_browser

        # Browser state
        self._playwright = None
        self._browser = None
        self._context = None
        self._selenium_driver = None
        self._using_playwright = False
        self._current_engine = None

        # Statistics
        self._stats = {
            "pages_loaded": 0,
            "jobs_extracted": 0,
            "errors": 0,
            "playwright_attempts": 0,
            "selenium_attempts": 0
        }

    async def __aenter__(self):
        """Async context manager entry - initialize browser."""
        await self._initialize_browser()
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit - cleanup browser."""
        await self._cleanup()

    async def _initialize_browser(self) -> None:
        """Initialize browser with fallback support."""
        if self.preferred_browser == "playwright":
            try:
                await self._init_playwright()
                return
            except Exception as e:
                self.logger.warning(f"Playwright initialization failed: {e}")
                self.logger.info("Falling back to Selenium...")

        # Try Selenium
        try:
            self._init_selenium()
        except Exception as e:
            self.logger.error(f"Selenium initialization failed: {e}")
            raise RuntimeError("Failed to initialize any browser automation")

    async def _init_playwright(self) -> None:
        """Initialize Playwright browser."""
        try:
            from playwright.async_api import async_playwright
        except ImportError:
            raise ImportError("Playwright not installed. Run: pip install playwright && playwright install")

        self._stats["playwright_attempts"] += 1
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

        # Create browser context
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
        ''')

        self._using_playwright = True

    def _init_selenium(self) -> None:
        """Initialize Selenium WebDriver."""
        try:
            from selenium import webdriver
            from selenium.webdriver.chrome.service import Service
            from selenium.webdriver.chrome.options import Options
            from webdriver_manager.chrome import ChromeDriverManager
        except ImportError:
            raise ImportError("Selenium not installed. Run: pip install selenium webdriver-manager")

        self._stats["selenium_attempts"] += 1

        options = Options()

        if self.headless:
            options.add_argument('--headless=new')

        # Anti-detection options
        options.add_argument('--disable-blink-features=AutomationControlled')
        options.add_argument('--disable-dev-shm-usage')
        options.add_argument('--no-sandbox')
        options.add_argument('--disable-gpu')
        options.add_argument(f'user-agent={random.choice(self.USER_AGENTS)}')
        options.add_argument('--window-size=1920,1080')

        # Disable automation flags
        options.add_experimental_option('excludeSwitches', ['enable-automation'])
        options.add_experimental_option('useAutomationExtension', False)

        # Proxy support
        if self.proxy_manager:
            # Note: For Selenium, we'd need to handle proxy differently for auth
            # This is a simplified version
            pass

        try:
            service = Service(ChromeDriverManager().install())
            self._selenium_driver = webdriver.Chrome(service=service, options=options)

            # Execute stealth scripts
            self._selenium_driver.execute_cdp_cmd('Page.addScriptToEvaluateOnNewDocument', {
                'source': '''
                    Object.defineProperty(navigator, 'webdriver', {
                        get: () => undefined
                    });
                '''
            })

            self._using_playwright = False
            self._current_engine = "selenium-chrome"
            self.logger.info("Selenium Chrome initialized")

        except Exception as e:
            self.logger.error(f"Failed to initialize Selenium: {e}")
            raise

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

        if self._selenium_driver:
            try:
                self._selenium_driver.quit()
            except Exception:
                pass
            self._selenium_driver = None

        self.logger.info("Browser cleanup complete")

    def _build_search_url(self, query: str, page_num: int, filters: Optional[Dict[str, Any]] = None) -> str:
        """
        Build Dice.com search URL with filters.

        Args:
            query: Search query
            page_num: Page number
            filters: Optional filters dict with keys:
                - location: City, state, or ZIP
                - radius: Search radius in miles
                - workType: 'remote', 'hybrid', 'onsite'
                - employmentTypes: List of ['FULL_TIME', 'CONTRACT', 'PART_TIME', 'THIRD_PARTY']
                - minSalary: Minimum salary
                - maxSalary: Maximum salary
                - postedDate: 'ONE', 'THREE', 'SEVEN', 'THIRTY'

        Returns:
            Full search URL with query parameters
        """
        params = {
            'q': query,
            'page': page_num
        }

        if filters:
            # Location and radius
            if filters.get('location'):
                params['location'] = filters['location']
            if filters.get('radius'):
                params['radius'] = filters['radius']

            # Work type (remote/hybrid/onsite)
            work_type = filters.get('workType', '')
            if work_type == 'remote':
                params['filters.isRemote'] = 'true'
            elif work_type == 'hybrid':
                params['filters.workplaceTypes'] = 'Hybrid'
            elif work_type == 'onsite':
                params['filters.workplaceTypes'] = 'On-Site'

            # Employment types
            emp_types = filters.get('employmentTypes', [])
            if emp_types:
                params['filters.employmentType'] = '|'.join(emp_types)

            # Salary
            if filters.get('minSalary'):
                params['filters.minSalary'] = filters['minSalary']
            if filters.get('maxSalary'):
                params['filters.maxSalary'] = filters['maxSalary']

            # Posted date (days: ONE, THREE, SEVEN, THIRTY)
            if filters.get('postedDate'):
                params['filters.postedDate'] = filters['postedDate']

        return f"{self.BASE_URL}?{urlencode(params)}"

    async def search_jobs(
        self,
        query: str,
        limit: int = 20,
        filters: Optional[Dict[str, Any]] = None,
        page_size: int = 20,
        progress_callback: Optional[Callable] = None,
        job_callback: Optional[Callable] = None
    ) -> Tuple[List[JobSummary], int]:
        """
        Search for jobs on Dice.com.

        Args:
            query: Job search query
            limit: Maximum number of jobs to return
            filters: Optional search filters (location, workType, salary, etc.)
            page_size: Jobs per page
            progress_callback: Optional progress callback
            job_callback: Optional callback called when each job is discovered

        Returns:
            Tuple of (list of JobSummary, total count)
        """
        jobs: List[JobSummary] = []
        total_count = 0
        page = 1
        max_pages = (limit + page_size - 1) // page_size

        # Store filters for use in page methods
        self._current_filters = filters

        while len(jobs) < limit and page <= max_pages:
            try:
                if progress_callback:
                    await progress_callback(
                        "searching",
                        len(jobs),
                        limit,
                        f"Searching page {page}..."
                    )

                # Rate limit
                wait_time = await self.rate_limiter.wait()
                self.logger.debug(f"Rate limit wait: {wait_time:.2f}s")

                # Search page
                if self._using_playwright:
                    page_jobs, count = await self._search_page_playwright(query, page)
                else:
                    page_jobs, count = self._search_page_selenium(query, page)

                if count > 0 and total_count == 0:
                    total_count = count

                if not page_jobs:
                    self.logger.warning(f"No jobs found on page {page}")
                    break

                # Emit job_callback for each discovered job (respecting limit)
                jobs_added_this_page = 0
                for job in page_jobs:
                    if len(jobs) >= limit:
                        break  # Stop if we've reached the limit
                    jobs.append(job)
                    jobs_added_this_page += 1
                    if job_callback:
                        try:
                            await job_callback(job, page)
                        except Exception as cb_err:
                            self.logger.debug(f"Job callback error: {cb_err}")

                self.rate_limiter.on_success()
                self._stats["jobs_extracted"] += jobs_added_this_page

                self.logger.info(f"Page {page}: Added {jobs_added_this_page} jobs (total: {len(jobs)}/{limit})")

                # Stop pagination if we've reached the limit
                if len(jobs) >= limit:
                    self.logger.info(f"Reached job limit of {limit}")
                    break
                page += 1

            except Exception as e:
                self.logger.error(f"Error on page {page}: {e}")
                self.rate_limiter.on_error()
                self._stats["errors"] += 1

                # Try to recover with Selenium if using Playwright
                if self._using_playwright:
                    self.logger.info("Attempting to fall back to Selenium...")
                    try:
                        await self._cleanup()
                        self._init_selenium()
                    except Exception as fallback_error:
                        self.logger.error(f"Fallback failed: {fallback_error}")
                        break
                else:
                    break

        return jobs[:limit], total_count

    async def _search_page_playwright(self, query: str, page_num: int) -> Tuple[List[JobSummary], int]:
        """
        Search a single page using Playwright.

        Args:
            query: Search query
            page_num: Page number

        Returns:
            Tuple of (list of JobSummary, total count)
        """
        page = await self._context.new_page()

        try:
            # Build URL with filters
            url = self._build_search_url(query, page_num, getattr(self, '_current_filters', None))
            self.logger.debug(f"Loading: {url}")

            # Navigate - use 'domcontentloaded' instead of 'networkidle' for faster loading
            await page.goto(url, wait_until='domcontentloaded', timeout=60000)
            self._stats["pages_loaded"] += 1

            # Wait for dynamic content to load
            await asyncio.sleep(5)  # Wait longer for React to render

            # Try to extract jobs using JavaScript evaluation (most reliable for React apps)
            jobs, total_count = await self._extract_jobs_via_js_playwright(page)

            if jobs:
                self.logger.info(f"Extracted {len(jobs)} jobs via JavaScript evaluation")
                return jobs, total_count

            # Fallback: try DOM-based extraction
            self.logger.info("Falling back to DOM-based extraction...")

            # Find job cards using various selectors
            cards, selector = await self._find_job_cards_playwright(page)

            if not cards:
                self.logger.warning("No job cards found on page")
                # Save screenshot for debugging
                try:
                    debug_path = f"debug_page_{page_num}.png"
                    await page.screenshot(path=debug_path)
                    self.logger.info(f"Debug screenshot saved to {debug_path}")
                except Exception:
                    pass
                return [], 0

            self.logger.info(f"Found {len(cards)} job cards using selector: {selector}")

            # Extract total count
            if total_count == 0:
                total_count = await self._extract_total_count_playwright(page)

            # Extract job data from each card
            jobs = []
            for card in cards:
                try:
                    job = await self._extract_job_from_card_playwright(card)
                    if job and validate_job_data(job.__dict__):
                        jobs.append(job)
                except Exception as e:
                    self.logger.debug(f"Failed to extract job from card: {e}")

            return jobs, total_count

        finally:
            await page.close()

    async def _extract_jobs_via_js_playwright(self, page: Any) -> Tuple[List[JobSummary], int]:
        """
        Extract jobs by evaluating JavaScript in the browser context.
        This works better for React-rendered pages.
        Uses text parsing since Dice.com uses Tailwind CSS without semantic class names.
        """
        try:
            # First, check what we have on the page
            page_info = await page.evaluate('''() => {
                return {
                    url: window.location.href,
                    title: document.title,
                    bodyLength: document.body.innerHTML.length,
                    allLinks: document.querySelectorAll('a').length,
                    jobDetailLinks: document.querySelectorAll('a[href*="/job-detail/"]').length
                };
            }''')
            self.logger.debug(f"Page info: {page_info}")

            # Evaluate JavaScript to extract job data from the rendered page
            result = await page.evaluate('''() => {
                const jobs = [];
                let totalCount = 0;
                const debugInfo = [];

                // Try to find total count from page text
                const bodyText = document.body.innerText;
                const countMatch = bodyText.match(/([\\d,]+)\\s+(?:python\\s+)?jobs?(?:\\s+found)?/i);
                if (countMatch) {
                    totalCount = parseInt(countMatch[1].replace(/,/g, ''), 10);
                }

                // Helper function to identify location patterns
                function isLikelyLocation(text) {
                    if (!text) return false;
                    const locationPatterns = [
                        /\\b(remote|hybrid|on-?site)\\b/i,
                        /\\b(AL|AK|AZ|AR|CA|CO|CT|DE|FL|GA|HI|ID|IL|IN|IA|KS|KY|LA|ME|MD|MA|MI|MN|MS|MO|MT|NE|NV|NH|NJ|NM|NY|NC|ND|OH|OK|OR|PA|RI|SC|SD|TN|TX|UT|VT|VA|WA|WV|WI|WY)\\b/,
                        /\\b(Alabama|Alaska|Arizona|Arkansas|California|Colorado|Connecticut|Delaware|Florida|Georgia|Hawaii|Idaho|Illinois|Indiana|Iowa|Kansas|Kentucky|Louisiana|Maine|Maryland|Massachusetts|Michigan|Minnesota|Mississippi|Missouri|Montana|Nebraska|Nevada|New Hampshire|New Jersey|New Mexico|New York|North Carolina|North Dakota|Ohio|Oklahoma|Oregon|Pennsylvania|Rhode Island|South Carolina|South Dakota|Tennessee|Texas|Utah|Vermont|Virginia|Washington|West Virginia|Wisconsin|Wyoming)\\b/i,
                        /\\b(District of Columbia|DC)\\b/i,
                        /\\b\\d{5}\\b/,  // ZIP code
                        /\\bin\\s+[A-Z][a-z]+/  // "in City"
                    ];
                    return locationPatterns.some(p => p.test(text));
                }

                // Helper to identify posted date patterns
                function isLikelyPostedDate(text) {
                    if (!text) return false;
                    const datePatterns = [
                        /^today$/i,
                        /^\\d+\\s*(d|day|days|h|hour|hours|w|week|weeks|m|month|months)\\s*ago$/i,
                        /^posted\\s/i,
                        /^just\\s+now$/i,
                        /^yesterday$/i
                    ];
                    return datePatterns.some(p => p.test(text.trim()));
                }

                // Helper to identify salary patterns
                function isLikelySalary(text) {
                    if (!text) return false;
                    return /(\\$[\\d,]+|\\d+k|\\d+K|\\/hr|\\/hour|\\/year|\\/yr|per hour|per year|salary)/i.test(text);
                }

                // Helper to identify employment type
                function isLikelyEmploymentType(text) {
                    if (!text) return false;
                    const typePatterns = [
                        /\\b(full[-\\s]?time|part[-\\s]?time|contract|contractor|c2c|w2|1099|temp|temporary|permanent|freelance)\\b/i
                    ];
                    return typePatterns.some(p => p.test(text));
                }

                // Find all job-detail links and extract data from their parent cards
                const jobLinks = document.querySelectorAll('a[href*="/job-detail/"]');
                const processedIds = new Set();

                for (const link of jobLinks) {
                    const href = link.getAttribute('href') || '';
                    const match = href.match(/job-detail\\/([a-f0-9-]+)/i);
                    if (!match) continue;

                    const jobId = match[1];

                    // Get title from the link FIRST before marking as processed
                    let title = link.textContent?.trim() || '';

                    // Skip non-title links (like "Apply Now", "Easy Apply", empty, etc.)
                    // DON'T add to processedIds yet - we might find the real title link later
                    if (!title || title.length < 3 ||
                        title.toLowerCase() === 'apply now' ||
                        title.toLowerCase() === 'apply' ||
                        title.toLowerCase() === 'easy apply' ||
                        title.toLowerCase().includes('view details')) {
                        continue;
                    }

                    // NOW mark as processed - we have a valid title
                    if (processedIds.has(jobId)) continue;
                    processedIds.add(jobId);

                    // Find the parent card - go up until we find a container with multiple children
                    let card = link.parentElement;
                    for (let i = 0; i < 10 && card; i++) {
                        // Look for card-like containers
                        if (card.className && (
                            card.className.includes('rounded-lg') ||
                            card.className.includes('shadow') ||
                            card.className.includes('border') ||
                            card.className.includes('card') ||
                            card.className.includes('Card')
                        )) {
                            // Check if this has substantial content
                            if (card.innerText && card.innerText.length > 100) {
                                break;
                            }
                        }
                        card = card.parentElement;
                    }

                    if (!card) {
                        // Fallback: just use some parent
                        card = link.parentElement?.parentElement?.parentElement?.parentElement;
                    }

                    // Parse card text content
                    let company = '';
                    let location = '';
                    let salary = '';
                    let postedDate = '';
                    let employmentType = '';

                    if (card) {
                        // Get all text content split by visual structure
                        const cardText = card.innerText || '';
                        const lines = cardText.split('\\n')
                            .map(l => l.trim())
                            .filter(l => l && l.length > 0);

                        // Debug first few jobs
                        if (jobs.length < 2) {
                            debugInfo.push('Card lines for ' + jobId.substring(0, 8) + ': ' +
                                JSON.stringify(lines.slice(0, 10)));
                        }

                        // Parse each line
                        for (const line of lines) {
                            // Skip the title itself
                            if (line === title) continue;
                            // Skip UI elements
                            if (line === 'Apply Now' || line === 'Apply' || line === 'Save' ||
                                line === 'Easy Apply') continue;

                            // Check for salary (max 100 chars to avoid capturing descriptions)
                            if (!salary && line.length < 100 && isLikelySalary(line)) {
                                salary = line;
                                continue;
                            }

                            // Check for posted date
                            if (!postedDate && isLikelyPostedDate(line)) {
                                postedDate = line;
                                continue;
                            }

                            // Check for location
                            if (!location && isLikelyLocation(line)) {
                                location = line;
                                continue;
                            }

                            // Check for employment type
                            if (!employmentType && isLikelyEmploymentType(line)) {
                                employmentType = line;
                                continue;
                            }

                            // First unidentified line is likely company name
                            if (!company && line.length > 2 && line.length < 100 &&
                                !line.includes('About the') && !line.includes('...')) {
                                company = line;
                            }
                        }

                        // Alternative: look for company link
                        if (!company) {
                            const companyLink = card.querySelector('a[href*="/company/"]');
                            if (companyLink) {
                                company = companyLink.textContent?.trim() || '';
                            }
                        }

                        // Look for location in specific spots
                        if (!location) {
                            // Check for elements with location-like content
                            const allText = card.querySelectorAll('span, div, p');
                            for (const el of allText) {
                                const text = el.textContent?.trim();
                                if (text && isLikelyLocation(text) && text.length < 100) {
                                    location = text;
                                    break;
                                }
                            }
                        }
                    }

                    jobs.push({
                        id: jobId,
                        title: title,
                        company_name: company || 'Unknown Company',
                        location: location || null,
                        salary: salary || null,
                        posted_date: postedDate || null,
                        employment_type: employmentType || null,
                        detail_url: href.startsWith('/') ? 'https://www.dice.com' + href : href
                    });
                }

                debugInfo.push('Extracted ' + jobs.length + ' jobs, totalCount: ' + totalCount);
                return { jobs, totalCount, debugInfo };
            }''')

            # Log debug info
            if result and result.get('debugInfo'):
                for info in result['debugInfo'][:5]:  # First 5 debug messages
                    self.logger.debug(f"JS extraction: {info}")

            if result and result.get('jobs'):
                from .schema import JobLocation, JobSalary
                jobs = []
                for j in result['jobs']:
                    # Parse location
                    location_str = j.get('location', '')
                    location = JobLocation(display=location_str) if location_str else JobLocation()

                    # Parse salary
                    salary_str = j.get('salary', '')
                    salary = JobSalary(display=salary_str) if salary_str else None

                    # Parse posted date (e.g., "Today", "2d ago", "1 week ago")
                    posted_date = None
                    # We'll keep it as None since parsing relative dates is complex

                    jobs.append(JobSummary(
                        id=j['id'],
                        title=j['title'],
                        company_name=j['company_name'],
                        location=location,
                        salary=salary,
                        posted_date=posted_date,
                        employment_type=j.get('employment_type'),
                        detail_url=j.get('detail_url') or ''
                    ))
                return jobs, result.get('totalCount', 0)

        except Exception as e:
            self.logger.error(f"JavaScript extraction failed: {e}")

        return [], 0

    async def _find_job_cards_playwright(self, page: Any) -> Tuple[Optional[List], Optional[str]]:
        """Find job cards using various selector strategies."""
        # List of selectors to try in order
        selectors_to_try = [
            'dhi-search-card',
            '[data-cy="search-card"]',
            '[data-testid="search-card"]',
            '.search-card',
            'a[href*="/job-detail/"]',
            '[class*="SearchCard"]',
            '[class*="jobCard"]',
            '[class*="job-card"]',
            'article',
        ]

        for selector in selectors_to_try:
            try:
                elements = await page.query_selector_all(selector)
                if elements and len(elements) >= 1:
                    self.logger.debug(f"Found {len(elements)} elements with selector: {selector}")
                    return elements, selector
            except Exception as e:
                self.logger.debug(f"Selector {selector} failed: {e}")

        return None, None

    async def _extract_job_from_card_playwright(self, card: Any) -> Optional[JobSummary]:
        """Extract job summary from a card element (Playwright)."""
        config = self.selector_config

        # Get title and URL
        title_selectors = config.get_selectors("search_page", "job_title")
        title = await self.selector_finder.extract_text_playwright(card, title_selectors)
        detail_url = await self.selector_finder.extract_attribute_playwright(card, title_selectors, "href")

        if not title:
            return None

        # Extract job ID from URL or card attributes
        job_id = None
        if detail_url:
            # Try to extract ID from URL
            match = re.search(r'/job-detail/([a-f0-9-]+)', detail_url)
            if match:
                job_id = match.group(1)

            # Make URL absolute
            if detail_url.startswith('/'):
                detail_url = f"https://www.dice.com{detail_url}"

        if not job_id:
            # Try card attributes
            id_attrs = config.get_selectors("search_page", "job_id_attribute")
            for attr in id_attrs:
                try:
                    job_id = await card.get_attribute(attr)
                    if job_id:
                        break
                except Exception:
                    continue

        if not job_id:
            job_id = str(uuid.uuid4())

        # Extract other fields
        company_selectors = config.get_selectors("search_page", "company")
        company = await self.selector_finder.extract_text_playwright(card, company_selectors)

        location_text = await self.selector_finder.extract_text_playwright(card, location_selectors)
        location = JobLocation(display=location_text) if location_text else JobLocation()

        salary_selectors = config.get_selectors("search_page", "salary")
        salary_text = await self.selector_finder.extract_text_playwright(card, salary_selectors)
        salary = JobSalary(display=salary_text) if salary_text else None

        posted_selectors = config.get_selectors("search_page", "posted_date")
        posted_date = await self.selector_finder.extract_text_playwright(card, posted_selectors)

        employment_selectors = config.get_selectors("search_page", "employment_type")
        employment_type = await self.selector_finder.extract_text_playwright(card, employment_selectors)

        return JobSummary(
            id=job_id,
            title=title,
            company_name=company or "Unknown Company",
            location=location,
            salary=salary,
            posted_date=posted_date,
            employment_type=employment_type,
            detail_url=detail_url
        )

    async def _extract_total_count_playwright(self, page: Any) -> int:
        """Extract total job count from search results page."""
        config = self.selector_config
        pagination = config.config.get("search_page", {}).get("pagination", {})
        selectors = pagination.get("total_results", [])

        for selector in selectors:
            try:
                element = await page.query_selector(selector)
                if element:
                    text = await element.inner_text()
                    # Extract number from text like "1,234 jobs found"
                    match = re.search(r'[\d,]+', text)
                    if match:
                        return int(match.group().replace(',', ''))
            except Exception:
                continue

        return 0

    def _search_page_selenium(self, query: str, page_num: int) -> Tuple[List[JobSummary], int]:
        """
        Search a single page using Selenium.

        Args:
            query: Search query
            page_num: Page number

        Returns:
            Tuple of (list of JobSummary, total count)
        """
        from selenium.webdriver.common.by import By
        from selenium.webdriver.support.ui import WebDriverWait
        from selenium.webdriver.support import expected_conditions as EC
        from bs4 import BeautifulSoup

        # Build URL with filters
        url = self._build_search_url(query, page_num, getattr(self, '_current_filters', None))
        self.logger.debug(f"Loading: {url}")

        # Navigate
        self._selenium_driver.get(url)
        self._stats["pages_loaded"] += 1

        # Wait for content
        time.sleep(3)  # Allow dynamic content to load

        # Check for DOM changes
        self.selector_finder.check_dom_structure_selenium(self._selenium_driver)

        # Find job cards
        cards, selector = self.selector_finder.find_elements_selenium(
            self._selenium_driver, "search_page", "job_card", multiple=True
        )

        if not cards:
            self.logger.warning("No job cards found on page")
            return [], 0

        self.logger.info(f"Found {len(cards)} job cards using selector: {selector}")

        # Extract total count
        total_count = self._extract_total_count_selenium()

        # Extract job data
        jobs = []
        for card in cards:
            try:
                job = self._extract_job_from_card_selenium(card)
                if job and validate_job_data(job.__dict__):
                    jobs.append(job)
            except Exception as e:
                self.logger.debug(f"Failed to extract job from card: {e}")

        return jobs, total_count

    def _extract_job_from_card_selenium(self, card: Any) -> Optional[JobSummary]:
        """Extract job summary from a card element (Selenium)."""
        from selenium.webdriver.common.by import By

        config = self.selector_config

        # Get title and URL
        title_selectors = config.get_selectors("search_page", "job_title")
        title = self.selector_finder.extract_text_selenium(card, title_selectors)
        detail_url = self.selector_finder.extract_attribute_selenium(card, title_selectors, "href")

        if not title:
            return None

        # Extract job ID
        job_id = None
        if detail_url:
            match = re.search(r'/job-detail/([a-f0-9-]+)', detail_url)
            if match:
                job_id = match.group(1)

            if detail_url.startswith('/'):
                detail_url = f"https://www.dice.com{detail_url}"

        if not job_id:
            id_attrs = config.get_selectors("search_page", "job_id_attribute")
            for attr in id_attrs:
                try:
                    job_id = card.get_attribute(attr)
                    if job_id:
                        break
                except Exception:
                    continue

        if not job_id:
            job_id = str(uuid.uuid4())

        # Extract other fields
        company_selectors = config.get_selectors("search_page", "company")
        company = self.selector_finder.extract_text_selenium(card, company_selectors)

        location_selectors = config.get_selectors("search_page", "location")
        location_text = self.selector_finder.extract_text_selenium(card, location_selectors)
        location = JobLocation(display=location_text) if location_text else JobLocation()

        salary_selectors = config.get_selectors("search_page", "salary")
        salary_text = self.selector_finder.extract_text_selenium(card, salary_selectors)
        salary = JobSalary(display=salary_text) if salary_text else None

        posted_selectors = config.get_selectors("search_page", "posted_date")
        posted_date = self.selector_finder.extract_text_selenium(card, posted_selectors)

        employment_selectors = config.get_selectors("search_page", "employment_type")
        employment_type = self.selector_finder.extract_text_selenium(card, employment_selectors)

        return JobSummary(
            id=job_id,
            title=title,
            company_name=company or "Unknown Company",
            location=location,
            salary=salary,
            posted_date=posted_date,
            employment_type=employment_type,
            detail_url=detail_url
        )

    def _extract_total_count_selenium(self) -> int:
        """Extract total job count from search results (Selenium)."""
        from selenium.webdriver.common.by import By

        config = self.selector_config
        pagination = config.config.get("search_page", {}).get("pagination", {})
        selectors = pagination.get("total_results", [])

        for selector in selectors:
            try:
                elements = self._selenium_driver.find_elements(By.CSS_SELECTOR, selector)
                if elements:
                    text = elements[0].text
                    match = re.search(r'[\d,]+', text)
                    if match:
                        return int(match.group().replace(',', ''))
            except Exception:
                continue

        return 0

    async def fetch_job_detail(self, job: JobSummary) -> Optional[JobDetail]:
        """
        Fetch full job details from detail page.

        Args:
            job: JobSummary with detail URL

        Returns:
            JobDetail with full information
        """
        if not job.detail_url:
            # Return job summary as detail
            return JobDetail(
                id=job.id,
                title=job.title,
                company_name=job.company_name,
                location=job.location,
                salary=job.salary,
                posted_date=job.posted_date,
                employment_type=job.employment_type,
                detail_url=job.detail_url,
                description="No detail URL available"
            )

        try:
            await self.rate_limiter.wait()

            if self._using_playwright:
                detail = await self._fetch_detail_playwright(job)
            else:
                detail = self._fetch_detail_selenium(job)

            if detail:
                self.rate_limiter.on_success()
            return detail

        except Exception as e:
            self.logger.error(f"Error fetching detail for {job.id}: {e}")
            self.rate_limiter.on_error()
            self._stats["errors"] += 1

            # Return partial detail
            return JobDetail(
                id=job.id,
                title=job.title,
                company_name=job.company_name,
                location=job.location,
                salary=job.salary,
                posted_date=job.posted_date,
                employment_type=job.employment_type,
                detail_url=job.detail_url,
                description=f"Error fetching details: {str(e)}"
            )

    async def _fetch_detail_playwright(self, job: JobSummary) -> Optional[JobDetail]:
        """Fetch job detail using Playwright."""
        page = await self._context.new_page()

        try:
            # Reduced timeout to 30s to fit within DetailsStage 45s wrapper
            await page.goto(job.detail_url, wait_until='domcontentloaded', timeout=30000)
            self._stats["pages_loaded"] += 1

            # Wait for job description to load - reduced timeout
            try:
                await page.wait_for_selector(
                    "[data-testid='jobDescriptionHtml'], [data-cy='jobDescription'], #jobDescription",
                    timeout=5000
                )
            except Exception:
                # If selector not found, minimal wait for dynamic content
                await asyncio.sleep(1)

            await asyncio.sleep(0.5)  # Brief pause for dynamic content

            config = self.selector_config

            # Extract description
            desc_selectors = config.get_selectors("detail_page", "description")
            description = None
            for selector in desc_selectors:
                try:
                    element = await page.query_selector(selector)
                    if element:
                        description = await element.inner_html()
                        if description and len(description) > 50:
                            # Clean HTML
                            from bs4 import BeautifulSoup
                            soup = BeautifulSoup(description, 'html.parser')
                            description = soup.get_text(separator='\n', strip=True)
                            self.logger.debug(f"Found description with selector: {selector} ({len(description)} chars)")
                            break
                except Exception as e:
                    self.logger.debug(f"Selector {selector} failed: {e}")
                    continue

            # Extract skills
            skills = []
            skill_selectors = config.get_selectors("detail_page", "skills")
            for selector in skill_selectors:
                try:
                    elements = await page.query_selector_all(selector)
                    for el in elements:
                        skill = await el.inner_text()
                        if skill and skill.strip():
                            skills.append(skill.strip())
                    if skills:
                        break
                except Exception:
                    continue

            return JobDetail(
                id=job.id,
                title=job.title,
                company_name=job.company_name,
                location=job.location,
                salary=job.salary,
                posted_date=job.posted_date,
                employment_type=job.employment_type,
                detail_url=job.detail_url,
                description=description or "No description available",
                skills=skills or []
            )

        finally:
            await page.close()

    def _fetch_detail_selenium(self, job: JobSummary) -> Optional[JobDetail]:
        """Fetch job detail using Selenium."""
        from selenium.webdriver.common.by import By
        from bs4 import BeautifulSoup

        self._selenium_driver.get(job.detail_url)
        self._stats["pages_loaded"] += 1

        time.sleep(3)  # Allow dynamic content

        config = self.selector_config

        # Extract description
        description = None
        desc_selectors = config.get_selectors("detail_page", "description")
        for selector in desc_selectors:
            try:
                elements = self._selenium_driver.find_elements(By.CSS_SELECTOR, selector)
                if elements:
                    html = elements[0].get_attribute('innerHTML')
                    if html:
                        soup = BeautifulSoup(html, 'html.parser')
                        description = soup.get_text(separator='\n', strip=True)
                        break
            except Exception:
                continue

        # Extract skills
        skills = []
        skill_selectors = config.get_selectors("detail_page", "skills")
        for selector in skill_selectors:
            try:
                elements = self._selenium_driver.find_elements(By.CSS_SELECTOR, selector)
                for el in elements:
                    skill = el.text
                    if skill and skill.strip():
                        skills.append(skill.strip())
                if skills:
                    break
            except Exception:
                continue

        return JobDetail(
            id=job.id,
            title=job.title,
            company_name=job.company_name,
            location=job.location,
            salary=job.salary,
            posted_date=job.posted_date,
            employment_type=job.employment_type,
            detail_url=job.detail_url,
            description=description or "No description available",
            skills=skills or []
        )

    def stats(self) -> Dict:
        """Get browser client statistics."""
        return {
            "using_playwright": self._using_playwright,
            "browser_engine": self._current_engine,
            "pages_loaded": self._stats["pages_loaded"],
            "jobs_extracted": self._stats["jobs_extracted"],
            "errors": self._stats["errors"],
            "playwright_attempts": self._stats["playwright_attempts"],
            "selenium_attempts": self._stats["selenium_attempts"],
            "rate_limiter": self.rate_limiter.stats(),
            "selectors": self.selector_config.stats()
        }
