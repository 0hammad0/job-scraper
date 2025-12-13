"""
Dice.com search results scraper.
Extracts job listings from search result pages.
"""

import json
import math
import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import quote_plus, urlencode

from bs4 import BeautifulSoup

from core.http_client import HTTPClient
from core.logger import get_logger

from .schema import JobLocation, JobSalary, JobSummary


class DiceSearchScraper:
    """
    Scraper for Dice.com job search results.

    Parses the embedded JSON data from Dice.com's Next.js pages
    to extract job listings efficiently.
    """

    BASE_URL = "https://www.dice.com/jobs"

    def __init__(self, http_client: HTTPClient):
        """
        Initialize the search scraper.

        Args:
            http_client: Configured HTTP client instance
        """
        self.client = http_client
        self.logger = get_logger("search")

    async def search(
        self,
        query: str,
        limit: int = 20,
        page_size: int = 20,
        progress_callback: Optional[Callable] = None
    ) -> List[JobSummary]:
        """
        Search for jobs and return list of JobSummary objects.

        Args:
            query: Job search query (e.g., "python developer")
            limit: Maximum number of jobs to return
            page_size: Number of results per page
            progress_callback: Optional callback for progress updates

        Returns:
            List of JobSummary objects
        """
        all_jobs: List[JobSummary] = []
        page = 1
        total_pages = None
        total_count = 0

        self.logger.info(f"Starting search for: '{query}' (limit: {limit})")

        while len(all_jobs) < limit:
            jobs, count = await self._fetch_page(query, page, page_size)

            if total_pages is None and count > 0:
                total_count = count
                total_pages = math.ceil(count / page_size)
                self.logger.info(f"Found {count} total jobs ({total_pages} pages)")

            if not jobs:
                self.logger.warning(f"No jobs found on page {page}")
                break

            all_jobs.extend(jobs)
            self.logger.info(f"Page {page}: fetched {len(jobs)} jobs (total: {len(all_jobs)})")

            if progress_callback:
                await progress_callback(
                    stage="searching",
                    current=len(all_jobs),
                    total=min(limit, total_count) if total_count else limit,
                    message=f"Searching page {page}..."
                )

            if page >= (total_pages or 1):
                break

            page += 1

        result = all_jobs[:limit]
        self.logger.info(f"Search complete: {len(result)} jobs")
        return result

    async def _fetch_page(
        self,
        query: str,
        page: int,
        page_size: int
    ) -> Tuple[List[JobSummary], int]:
        """
        Fetch a single search results page.

        Args:
            query: Search query
            page: Page number (1-indexed)
            page_size: Results per page

        Returns:
            Tuple of (jobs list, total count)
        """
        params = {
            "q": query,
            "countryCode": "US",
            "radius": "30",
            "radiusUnit": "mi",
            "page": str(page),
            "pageSize": str(page_size),
            "language": "en"
        }

        url = f"{self.BASE_URL}?{urlencode(params)}"
        html = await self.client.get(url, use_cache=False)

        if not html:
            self.logger.error(f"Failed to fetch page {page}")
            return [], 0

        return self._parse_search_results(html)

    def _parse_search_results(self, html: str) -> Tuple[List[JobSummary], int]:
        """
        Parse search results HTML to extract jobs.

        Dice.com uses Next.js, so we look for JSON data in:
        1. __NEXT_DATA__ script tag
        2. RSC payload in the HTML
        3. Inline JSON patterns

        Args:
            html: Raw HTML content

        Returns:
            Tuple of (jobs list, total count)
        """
        jobs = []
        total_count = 0

        soup = BeautifulSoup(html, "html.parser")

        # Strategy 1: Look for __NEXT_DATA__ script
        next_data = soup.find("script", id="__NEXT_DATA__")
        if next_data and next_data.string:
            try:
                data = json.loads(next_data.string)
                jobs, total_count = self._extract_from_next_data(data)
                if jobs:
                    return jobs, total_count
            except json.JSONDecodeError:
                pass

        # Strategy 2: Look for job data in script tags
        for script in soup.find_all("script"):
            script_text = script.string or ""

            # Look for job array patterns
            if '"data"' in script_text and '"id"' in script_text:
                extracted = self._extract_jobs_from_script(script_text)
                if extracted:
                    jobs.extend(extracted)

        # Strategy 3: Parse from RSC stream (React Server Components)
        if not jobs:
            jobs, total_count = self._parse_rsc_payload(html)

        # Strategy 4: Look for job cards in HTML directly
        if not jobs:
            jobs = self._parse_job_cards(soup)

        # Try to extract total count
        if total_count == 0:
            total_count = self._extract_total_count(html)

        return jobs, total_count

    def _extract_from_next_data(self, data: Dict) -> Tuple[List[JobSummary], int]:
        """Extract jobs from __NEXT_DATA__ JSON."""
        jobs = []
        total_count = 0

        try:
            # Navigate through Next.js data structure
            props = data.get("props", {})
            page_props = props.get("pageProps", {})

            # Look for job data in various locations
            search_data = page_props.get("searchResult", {}) or page_props.get("data", {})

            if "data" in search_data:
                job_list = search_data.get("data", [])
                total_count = search_data.get("meta", {}).get("totalResults", 0)

                for job_data in job_list:
                    job = self._parse_job_object(job_data)
                    if job:
                        jobs.append(job)

        except Exception as e:
            self.logger.debug(f"Next data extraction error: {e}")

        return jobs, total_count

    def _extract_jobs_from_script(self, script_text: str) -> List[JobSummary]:
        """Extract jobs from inline script content."""
        jobs = []

        # Pattern to find job objects
        patterns = [
            r'\{"id":"[a-f0-9-]+","[^}]*"title"[^}]+\}',
            r'\{"jobId":"[a-f0-9-]+","[^}]*\}',
        ]

        for pattern in patterns:
            for match in re.finditer(pattern, script_text):
                try:
                    # Try to parse as JSON, expanding to valid JSON
                    job_str = match.group(0)

                    # Find the complete JSON object
                    start = match.start()
                    depth = 0
                    end = start

                    for i, char in enumerate(script_text[start:], start):
                        if char == '{':
                            depth += 1
                        elif char == '}':
                            depth -= 1
                            if depth == 0:
                                end = i + 1
                                break

                    job_str = script_text[start:end]
                    job_data = json.loads(job_str)
                    job = self._parse_job_object(job_data)

                    if job and not any(j.id == job.id for j in jobs):
                        jobs.append(job)

                except (json.JSONDecodeError, ValueError):
                    continue

        return jobs

    def _parse_rsc_payload(self, html: str) -> Tuple[List[JobSummary], int]:
        """Parse React Server Components payload from HTML."""
        jobs = []
        total_count = 0

        # RSC data often appears as JSON arrays in script content
        try:
            # Look for job data patterns in the RSC stream
            job_pattern = r'"id"\s*:\s*"([a-f0-9-]{36})"[^}]*"title"\s*:\s*"([^"]+)"'

            for match in re.finditer(job_pattern, html):
                job_id = match.group(1)

                # Try to find the full job object around this match
                start = max(0, match.start() - 50)
                search_area = html[start:match.end() + 2000]

                # Find opening brace
                obj_start = search_area.rfind('{', 0, match.start() - start + 10)
                if obj_start == -1:
                    continue

                # Find matching closing brace
                depth = 0
                obj_end = obj_start

                for i, char in enumerate(search_area[obj_start:], obj_start):
                    if char == '{':
                        depth += 1
                    elif char == '}':
                        depth -= 1
                        if depth == 0:
                            obj_end = i + 1
                            break

                try:
                    job_str = search_area[obj_start:obj_end]
                    job_data = json.loads(job_str)

                    if job_data.get("id") and job_data.get("title"):
                        job = self._parse_job_object(job_data)
                        if job and not any(j.id == job.id for j in jobs):
                            jobs.append(job)

                except json.JSONDecodeError:
                    continue

        except Exception as e:
            self.logger.debug(f"RSC parse error: {e}")

        # Extract total count
        count_match = re.search(r'"total(?:Results?|Count)"\s*:\s*(\d+)', html)
        if count_match:
            total_count = int(count_match.group(1))

        return jobs, total_count

    def _parse_job_cards(self, soup: BeautifulSoup) -> List[JobSummary]:
        """Parse job cards from HTML elements."""
        jobs = []

        # Look for job card elements
        card_selectors = [
            'div[data-cy="search-card"]',
            'div[class*="job-card"]',
            'div[class*="JobCard"]',
            'a[data-testid="job-search-result"]',
        ]

        for selector in card_selectors:
            cards = soup.select(selector)
            for card in cards:
                try:
                    job = self._parse_card_element(card)
                    if job:
                        jobs.append(job)
                except Exception as e:
                    self.logger.debug(f"Card parse error: {e}")
                    continue

        return jobs

    def _parse_card_element(self, card) -> Optional[JobSummary]:
        """Parse a single job card element."""
        try:
            # Extract job ID from link or data attribute
            job_id = None
            link = card.find("a", href=re.compile(r"/job-detail/"))
            if link:
                href = link.get("href", "")
                id_match = re.search(r"/job-detail/([a-f0-9-]+)", href)
                if id_match:
                    job_id = id_match.group(1)

            if not job_id:
                job_id = card.get("data-id") or card.get("id")

            if not job_id:
                return None

            # Extract title
            title_elem = card.find(["h5", "h3", "a"], class_=re.compile(r"title|job-title", re.I))
            title = title_elem.get_text(strip=True) if title_elem else "Unknown"

            # Extract company
            company_elem = card.find(class_=re.compile(r"company|employer", re.I))
            company = company_elem.get_text(strip=True) if company_elem else "Unknown"

            # Extract location
            location_elem = card.find(class_=re.compile(r"location", re.I))
            location_str = location_elem.get_text(strip=True) if location_elem else ""

            return JobSummary(
                id=job_id,
                title=title,
                company_name=company,
                location=self._parse_location_string(location_str),
                detail_url=f"https://www.dice.com/job-detail/{job_id}"
            )

        except Exception:
            return None

    def _parse_job_object(self, data: Dict[str, Any]) -> Optional[JobSummary]:
        """
        Convert raw job dictionary to JobSummary.

        Args:
            data: Raw job data from JSON

        Returns:
            JobSummary or None if invalid
        """
        try:
            job_id = data.get("id") or data.get("guid") or data.get("jobId")
            if not job_id:
                return None

            # Parse location
            location_data = data.get("jobLocation", {})
            if isinstance(location_data, str):
                location = self._parse_location_string(location_data)
            else:
                location = JobLocation(
                    city=location_data.get("city"),
                    state=location_data.get("state"),
                    country=location_data.get("country", "US"),
                    display=location_data.get("displayName")
                )

            # Parse salary
            salary = None
            salary_data = data.get("salary") or data.get("compensation")
            if salary_data:
                if isinstance(salary_data, str):
                    salary = JobSalary(display=salary_data)
                elif isinstance(salary_data, dict):
                    salary = JobSalary(
                        min_amount=salary_data.get("min"),
                        max_amount=salary_data.get("max"),
                        currency=salary_data.get("currency", "USD"),
                        display=salary_data.get("display")
                    )

            # Parse dates
            posted_date = None
            if data.get("postedDate"):
                try:
                    posted_date = datetime.fromisoformat(
                        data["postedDate"].replace("Z", "+00:00")
                    )
                except (ValueError, AttributeError):
                    pass

            # Build detail URL
            detail_url = data.get("detailsPageUrl") or data.get("jobDetailUrl")
            if not detail_url:
                detail_url = f"https://www.dice.com/job-detail/{job_id}"
            elif not detail_url.startswith("http"):
                detail_url = f"https://www.dice.com{detail_url}"

            # Parse workplace types
            workplace_types = data.get("workplaceTypes", [])
            if isinstance(workplace_types, str):
                workplace_types = [workplace_types]

            return JobSummary(
                id=job_id,
                title=data.get("title", "Unknown"),
                company_name=data.get("companyName", "Unknown"),
                location=location,
                posted_date=posted_date,
                salary=salary,
                employment_type=data.get("employmentType"),
                employer_type=data.get("employerType"),
                workplace_types=workplace_types,
                is_remote=data.get("isRemote", False) or "Remote" in str(workplace_types),
                easy_apply=data.get("easyApply", False),
                is_featured=data.get("isFeatured", False),
                summary=data.get("summary"),
                detail_url=detail_url
            )

        except Exception as e:
            self.logger.debug(f"Job parse error: {e}")
            return None

    def _parse_location_string(self, location_str: str) -> JobLocation:
        """Parse location string into JobLocation object."""
        if not location_str:
            return JobLocation()

        parts = [p.strip() for p in location_str.split(",")]

        if len(parts) >= 3:
            return JobLocation(city=parts[0], state=parts[1], country=parts[2])
        elif len(parts) == 2:
            return JobLocation(city=parts[0], state=parts[1])
        elif len(parts) == 1:
            return JobLocation(city=parts[0])

        return JobLocation(display=location_str)

    def _extract_total_count(self, html: str) -> int:
        """Extract total job count from HTML."""
        patterns = [
            r'"totalResults?"\s*:\s*(\d+)',
            r'"total"\s*:\s*(\d+)',
            r'(\d+)\s+(?:jobs?|results?)\s+found',
            r'Showing\s+\d+\s*-\s*\d+\s+of\s+(\d+)',
        ]

        for pattern in patterns:
            match = re.search(pattern, html, re.IGNORECASE)
            if match:
                return int(match.group(1))

        return 0
