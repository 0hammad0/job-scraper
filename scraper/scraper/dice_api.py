"""
Dice.com client for job search and detail retrieval.
Extracts data from Dice.com pages using __NEXT_DATA__ JSON.
"""

import json
import re
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional, Tuple
from urllib.parse import urlencode, quote

from core.http_client import HTTPClient
from core.logger import get_logger

from .schema import JobDetail, JobLocation, JobSalary, JobSummary


class DiceAPIClient:
    """
    Client for scraping Dice.com job listings.

    Extracts job data from the __NEXT_DATA__ JSON embedded in Dice.com pages,
    which is more reliable than calling internal APIs directly.
    """

    BASE_URL = "https://www.dice.com/jobs"
    DETAIL_URL = "https://www.dice.com/job-detail"

    def __init__(self, http_client: HTTPClient):
        """
        Initialize the Dice client.

        Args:
            http_client: Configured HTTP client instance
        """
        self.client = http_client
        self.logger = get_logger("dice_api")

    def _build_search_url(
        self,
        query: str,
        page: int = 1,
        page_size: int = 20,
        filters: Optional[Dict[str, Any]] = None
    ) -> str:
        """
        Build the search URL with query parameters.

        Args:
            query: Job search query
            page: Page number (1-indexed)
            page_size: Results per page
            filters: Optional filters

        Returns:
            Complete search URL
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

        if filters:
            if filters.get("is_remote"):
                params["filters.isRemote"] = "true"
            if filters.get("posted_date"):
                params["filters.postedDate"] = filters["posted_date"]

        return f"{self.BASE_URL}?{urlencode(params)}"

    def _extract_next_data(self, html: str) -> Optional[Dict[str, Any]]:
        """
        Extract job data from HTML page.

        Dice.com embeds job data in the page as JSON. We look for patterns
        that indicate job listings.

        Args:
            html: Raw HTML content

        Returns:
            Parsed JSON data or None
        """
        # First try traditional __NEXT_DATA__
        pattern = r'<script id="__NEXT_DATA__" type="application/json">(.*?)</script>'
        match = re.search(pattern, html, re.DOTALL)

        if match:
            try:
                return json.loads(match.group(1))
            except json.JSONDecodeError:
                pass

        # Dice.com uses React Server Components - data is embedded directly in HTML
        # Look for the searchResult object containing jobs
        try:
            # Find totalResults to confirm we have the right data
            total_match = re.search(r'"totalResults":(\d+)', html)
            if not total_match:
                self.logger.debug("No totalResults found in page")
                return None

            total_results = int(total_match.group(1))
            self.logger.debug(f"Found totalResults: {total_results}")

            # Extract individual job objects
            # Jobs have a specific structure with id, guid, detailsPageUrl, companyName, title
            jobs = []

            # Find all job entries by looking for the consistent pattern
            # Each job starts with {"id":" and contains key fields
            job_pattern = r'\{"id":"([a-f0-9]+)","guid":"([^"]+)","detailsPageUrl":"([^"]+)","clientBrandId":"([^"]+)","companyName":"([^"]*)"'

            for match in re.finditer(job_pattern, html):
                job_id = match.group(1)
                guid = match.group(2)
                details_url = match.group(3)
                company_name = match.group(5)

                # Get the full job object - find from this position to the next job or closing
                start_pos = match.start()

                # Find the end of this job object by counting braces
                brace_count = 0
                end_pos = start_pos
                in_string = False
                escape_next = False

                for i, char in enumerate(html[start_pos:], start_pos):
                    if escape_next:
                        escape_next = False
                        continue
                    if char == '\\':
                        escape_next = True
                        continue
                    if char == '"' and not escape_next:
                        in_string = not in_string
                        continue
                    if in_string:
                        continue
                    if char == '{':
                        brace_count += 1
                    elif char == '}':
                        brace_count -= 1
                        if brace_count == 0:
                            end_pos = i + 1
                            break

                if end_pos > start_pos:
                    job_str = html[start_pos:end_pos]
                    try:
                        job_obj = json.loads(job_str)
                        jobs.append(job_obj)
                    except json.JSONDecodeError as e:
                        self.logger.debug(f"Failed to parse job JSON: {e}")
                        continue

            if jobs:
                self.logger.info(f"Extracted {len(jobs)} jobs from page")
                return {
                    "props": {
                        "pageProps": {
                            "searchResult": {
                                "data": jobs,
                                "totalHits": total_results
                            }
                        }
                    }
                }

        except Exception as e:
            self.logger.error(f"Error extracting React data: {e}")

        self.logger.error("Could not find job data in page")
        return None

    async def search_jobs(
        self,
        query: str,
        limit: int = 20,
        page_size: int = 20,
        filters: Optional[Dict[str, Any]] = None,
        progress_callback: Optional[Callable] = None
    ) -> Tuple[List[JobSummary], int]:
        """
        Search for jobs on Dice.com.

        Args:
            query: Job search query
            limit: Maximum total jobs to return
            page_size: Results per page (max 100)
            filters: Optional filters dict
            progress_callback: Optional callback for progress updates

        Returns:
            Tuple of (list of JobSummary objects, total count)
        """
        all_jobs: List[JobSummary] = []
        page = 1
        total_count = 0

        self.logger.info(f"Starting search for: '{query}' (limit: {limit})")

        while len(all_jobs) < limit:
            url = self._build_search_url(query, page, page_size, filters)
            self.logger.debug(f"Fetching page {page}: {url[:80]}...")

            html = await self.client.get(url, use_cache=True)

            if not html:
                self.logger.error(f"Failed to fetch search page {page}")
                break

            # Extract __NEXT_DATA__
            next_data = self._extract_next_data(html)
            if not next_data:
                self.logger.error("Failed to extract data from page")
                break

            # Parse jobs from the data
            jobs, count = self._parse_search_data(next_data)

            if page == 1:
                total_count = count
                self.logger.info(f"Found {count} total jobs")

            if not jobs:
                self.logger.warning(f"No jobs on page {page}")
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

            # Check if we've reached the end
            if len(jobs) < page_size:
                break

            total_pages = (total_count + page_size - 1) // page_size if total_count else 1
            if page >= total_pages:
                break

            page += 1

        result = all_jobs[:limit]
        self.logger.info(f"Search complete: {len(result)} jobs")
        return result, total_count

    def _parse_search_data(self, next_data: Dict[str, Any]) -> Tuple[List[JobSummary], int]:
        """
        Parse job data from __NEXT_DATA__.

        Args:
            next_data: Parsed __NEXT_DATA__ JSON

        Returns:
            Tuple of (list of jobs, total count)
        """
        jobs = []
        total_count = 0

        try:
            # Navigate to the jobs data - structure may vary
            props = next_data.get("props", {})
            page_props = props.get("pageProps", {})

            # Try different possible locations for job data
            search_data = page_props.get("searchResult", {}) or page_props.get("data", {})

            # Get total count
            total_count = search_data.get("totalHits", 0) or search_data.get("count", 0)

            # Get jobs array
            job_list = search_data.get("data", []) or search_data.get("jobs", [])

            if not job_list:
                # Try alternate structure
                job_list = page_props.get("jobs", [])

            for job_data in job_list:
                try:
                    job = self._parse_job_summary(job_data)
                    if job:
                        jobs.append(job)
                except Exception as e:
                    self.logger.debug(f"Failed to parse job: {e}")
                    continue

        except Exception as e:
            self.logger.error(f"Error parsing search data: {e}")

        return jobs, total_count

    def _parse_job_summary(self, data: Dict[str, Any]) -> Optional[JobSummary]:
        """
        Parse a single job from search results.

        Args:
            data: Raw job data dict

        Returns:
            JobSummary or None if invalid
        """
        try:
            # Get job ID - try multiple fields
            job_id = data.get("id") or data.get("guid") or data.get("positionId")
            if not job_id:
                return None

            # Parse location
            location_data = data.get("jobLocation", {}) or data.get("location", {})
            if isinstance(location_data, str):
                location = JobLocation(display=location_data)
            elif isinstance(location_data, dict):
                location = JobLocation(
                    city=location_data.get("city"),
                    state=location_data.get("state"),
                    country=location_data.get("country", "US"),
                    display=location_data.get("displayName") or location_data.get("display")
                )
            else:
                location = JobLocation()

            # Parse salary
            salary = None
            salary_data = data.get("salary") or data.get("compensation")
            if salary_data:
                if isinstance(salary_data, str):
                    salary = JobSalary(display=salary_data)
                elif isinstance(salary_data, dict):
                    salary = JobSalary(
                        min_amount=salary_data.get("min") or salary_data.get("minValue"),
                        max_amount=salary_data.get("max") or salary_data.get("maxValue"),
                        currency=salary_data.get("currency", "USD"),
                        display=salary_data.get("display") or salary_data.get("displayValue")
                    )

            # Parse dates
            posted_date = self._parse_date(data.get("postedDate") or data.get("datePosted"))
            modified_date = self._parse_date(data.get("modifiedDate"))

            # Build detail URL
            detail_url = data.get("detailsPageUrl") or data.get("url", "")
            if not detail_url:
                detail_url = f"{self.DETAIL_URL}/{job_id}"
            elif not detail_url.startswith("http"):
                detail_url = f"https://www.dice.com{detail_url}"

            # Parse workplace types
            workplace_types = data.get("workplaceTypes", []) or data.get("workModes", [])
            if isinstance(workplace_types, str):
                workplace_types = [workplace_types]

            # Check remote status
            is_remote = (
                data.get("isRemote", False) or
                data.get("remote", False) or
                "Remote" in str(workplace_types)
            )

            return JobSummary(
                id=str(job_id),
                title=data.get("title", "Unknown"),
                company_name=data.get("companyName") or data.get("company", {}).get("name", "Unknown"),
                location=location,
                posted_date=posted_date,
                modified_date=modified_date,
                salary=salary,
                employment_type=data.get("employmentType"),
                employer_type=data.get("employerType"),
                workplace_types=workplace_types,
                is_remote=is_remote,
                easy_apply=data.get("easyApply", False),
                is_featured=data.get("isHighlighted", False) or data.get("featured", False),
                summary=data.get("summary") or data.get("description", "")[:500],
                detail_url=detail_url
            )

        except Exception as e:
            self.logger.debug(f"Job parse error: {e}")
            return None

    def _parse_date(self, date_str: Optional[str]) -> Optional[datetime]:
        """Parse date string to datetime."""
        if not date_str:
            return None
        try:
            # Handle ISO format with Z
            if isinstance(date_str, str):
                date_str = date_str.replace("Z", "+00:00")
                return datetime.fromisoformat(date_str)
        except (ValueError, AttributeError):
            pass
        return None

    async def get_job_detail(self, job_id: str) -> Optional[Dict[str, Any]]:
        """
        Fetch full job details from detail page.

        Args:
            job_id: Job ID to fetch

        Returns:
            Raw job detail dict or None on failure
        """
        url = f"{self.DETAIL_URL}/{job_id}"

        html = await self.client.get(url, use_cache=True)

        if not html:
            self.logger.warning(f"Failed to fetch detail for job {job_id}")
            return None

        # Extract __NEXT_DATA__ from detail page
        next_data = self._extract_next_data(html)
        if not next_data:
            return None

        try:
            props = next_data.get("props", {})
            page_props = props.get("pageProps", {})

            # Job detail is usually in pageProps directly or under a key
            job_detail = page_props.get("job", {}) or page_props.get("jobDetail", {}) or page_props

            return job_detail
        except Exception as e:
            self.logger.error(f"Error extracting job detail: {e}")
            return None

    async def fetch_job_detail(self, job_summary: JobSummary) -> Optional[JobDetail]:
        """
        Fetch and parse full job details for a JobSummary.

        Args:
            job_summary: Basic job info from search results

        Returns:
            JobDetail with full information or None on failure
        """
        response = await self.get_job_detail(job_summary.id)

        if not response:
            # Return basic detail from summary if fetch fails
            return JobDetail(
                **job_summary.model_dump(),
                description=job_summary.summary or "Details not available",
                scraped_at=datetime.utcnow()
            )

        try:
            return self._parse_job_detail(response, job_summary)
        except Exception as e:
            self.logger.error(f"Detail parse error for {job_summary.id}: {e}")
            return JobDetail(
                **job_summary.model_dump(),
                description=job_summary.summary or "Details not available",
                scraped_at=datetime.utcnow()
            )

    def _parse_job_detail(
        self,
        response: Dict[str, Any],
        job_summary: JobSummary
    ) -> JobDetail:
        """
        Parse job detail page data.

        Args:
            response: Extracted page data
            job_summary: Basic job info to extend

        Returns:
            JobDetail with full information
        """
        # Extract description - try multiple fields
        description = (
            response.get("description") or
            response.get("jobDescription") or
            response.get("details", {}).get("description", "") or
            ""
        )

        # Handle HTML description
        description_html = None
        if description and "<" in description:
            description_html = description
            # Simple HTML tag removal
            description = re.sub(r'<[^>]+>', ' ', description)
            description = re.sub(r'\s+', ' ', description).strip()

        # Extract skills
        skills = response.get("skills", []) or response.get("skillList", [])
        if isinstance(skills, str):
            skills = [s.strip() for s in skills.split(",") if s.strip()]
        elif isinstance(skills, list):
            parsed_skills = []
            for skill in skills:
                if isinstance(skill, str):
                    parsed_skills.append(skill.strip())
                elif isinstance(skill, dict):
                    skill_name = skill.get("name") or skill.get("skill", "")
                    if skill_name:
                        parsed_skills.append(skill_name.strip())
            skills = [s for s in parsed_skills if s]

        # Company info
        company_logo = response.get("companyLogoUrl") or response.get("company", {}).get("logo")
        company_profile = response.get("companyPageUrl") or response.get("company", {}).get("url")

        # Apply URL
        apply_url = response.get("applyUrl") or response.get("applicationUrl")
        if not apply_url:
            apply_url = job_summary.detail_url

        # Update salary if available
        salary = job_summary.salary
        salary_data = response.get("salary") or response.get("compensation")
        if salary_data:
            if isinstance(salary_data, dict):
                salary = JobSalary(
                    min_amount=salary_data.get("min") or salary_data.get("minValue"),
                    max_amount=salary_data.get("max") or salary_data.get("maxValue"),
                    currency=salary_data.get("currency", "USD"),
                    display=salary_data.get("display") or salary_data.get("displayValue")
                )
            elif isinstance(salary_data, str):
                salary = JobSalary(display=salary_data)

        return JobDetail(
            id=job_summary.id,
            title=response.get("title") or job_summary.title,
            company_name=response.get("companyName") or response.get("company", {}).get("name") or job_summary.company_name,
            location=job_summary.location,
            posted_date=job_summary.posted_date,
            modified_date=job_summary.modified_date,
            salary=salary,
            employment_type=response.get("employmentType") or job_summary.employment_type,
            employer_type=response.get("employerType") or job_summary.employer_type,
            workplace_types=job_summary.workplace_types,
            is_remote=job_summary.is_remote,
            easy_apply=job_summary.easy_apply,
            is_featured=job_summary.is_featured,
            summary=job_summary.summary,
            detail_url=job_summary.detail_url,
            description=description or job_summary.summary or "",
            description_html=description_html,
            skills=skills,
            requirements=response.get("requirements", []),
            benefits=response.get("benefits", []),
            company_logo_url=company_logo,
            company_profile_url=company_profile,
            apply_url=apply_url,
            scraped_at=datetime.utcnow()
        )
