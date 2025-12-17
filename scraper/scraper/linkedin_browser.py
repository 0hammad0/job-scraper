"""
Browser-based scraper for LinkedIn Jobs using Playwright.
Handles JavaScript-rendered content with stealth mode.
"""

import asyncio
import hashlib
import json
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus, urlencode

from .base_browser import BaseBrowserClient, AdaptiveRateLimiter
from .proxy_manager import ProxyManager
from .schema import JobDetail, JobLocation, JobSalary, JobSummary


class LinkedInBrowserClient(BaseBrowserClient):
    """
    Browser-based scraper for LinkedIn Jobs.

    Features:
    - Anonymous scraping (no login required)
    - Stealth mode to avoid detection
    - Handles JavaScript-rendered content
    - Extracts job descriptions from search results
    """

    BASE_URL = "https://www.linkedin.com/jobs/search"
    SOURCE_NAME = "linkedin"
    PAGE_SIZE = 25  # LinkedIn shows 25 jobs per page

    def __init__(
        self,
        headless: bool = True,
        proxy_manager: Optional[ProxyManager] = None,
        rate_limiter: Optional[AdaptiveRateLimiter] = None,
    ):
        # LinkedIn needs slower rate limiting
        if rate_limiter is None:
            rate_limiter = AdaptiveRateLimiter(
                base_delay=3.0,
                min_delay=2.0,
                max_delay=60.0
            )
        super().__init__(headless, proxy_manager, rate_limiter)

    def _build_search_url(self, query: str, page_num: int, filters: Optional[Dict[str, Any]] = None) -> str:
        """
        Build LinkedIn Jobs search URL.

        Args:
            query: Search query
            page_num: Page number (LinkedIn uses 'start' parameter, 25 jobs per page)
            filters: Optional filters (location, postedDate, etc.)

        Returns:
            Full search URL
        """
        # LinkedIn uses 'start' parameter (0, 25, 50, etc.)
        start = (page_num - 1) * 25

        params = {
            'keywords': query,
            'start': start,
            'sortBy': 'R',  # Relevance
        }

        if filters:
            # Location
            if filters.get('location'):
                params['location'] = filters['location']

            # Posted date filter (f_TPR)
            # r86400 = past 24 hours, r604800 = past week, r2592000 = past month
            posted_date = filters.get('postedDate', '')
            if posted_date == '24h':
                params['f_TPR'] = 'r86400'
            elif posted_date in ('3d', '7d'):
                params['f_TPR'] = 'r604800'
            elif posted_date == '30d':
                params['f_TPR'] = 'r2592000'

            # Remote filter (f_WT)
            work_type = filters.get('workType', '')
            if work_type == 'remote':
                params['f_WT'] = '2'  # Remote
            elif work_type == 'hybrid':
                params['f_WT'] = '1'  # On-site (LinkedIn doesn't have hybrid filter in URL)
            elif work_type == 'onsite':
                params['f_WT'] = '1'

            # Experience level (f_E) - not commonly used but available
            # 1=Internship, 2=Entry, 3=Associate, 4=Mid-Senior, 5=Director, 6=Executive

        return f"{self.BASE_URL}?{urlencode(params)}"

    def _generate_job_id(self, job_url: str, title: str, company: str) -> str:
        """Generate a unique job ID from job data."""
        unique_str = job_url or f"{title}-{company}-linkedin"
        return hashlib.md5(unique_str.encode()).hexdigest()[:16]

    def _parse_posted_date(self, date_text: str) -> Optional[datetime]:
        """Parse LinkedIn's relative date format."""
        if not date_text:
            return None

        date_text = date_text.lower().strip()
        now = datetime.utcnow()

        try:
            if 'just now' in date_text or 'moment' in date_text:
                return now
            elif 'hour' in date_text:
                hours = int(re.search(r'(\d+)', date_text).group(1))
                return now - timedelta(hours=hours)
            elif 'day' in date_text:
                days = int(re.search(r'(\d+)', date_text).group(1))
                return now - timedelta(days=days)
            elif 'week' in date_text:
                weeks = int(re.search(r'(\d+)', date_text).group(1))
                return now - timedelta(weeks=weeks)
            elif 'month' in date_text:
                months = int(re.search(r'(\d+)', date_text).group(1))
                return now - timedelta(days=months * 30)
        except (AttributeError, ValueError):
            pass

        return None

    def _parse_location(self, location_text: str) -> JobLocation:
        """Parse location string into JobLocation object."""
        if not location_text:
            return JobLocation()

        location_text = location_text.strip()

        # Check for remote
        is_remote = 'remote' in location_text.lower()

        # Try to parse city, state format
        parts = [p.strip() for p in location_text.split(',')]

        city = parts[0] if parts else None
        state = parts[1] if len(parts) > 1 else None
        country = parts[2] if len(parts) > 2 else 'US'

        # Clean up remote from location
        if city and 'remote' in city.lower():
            city = city.replace('(Remote)', '').replace('Remote', '').strip()

        return JobLocation(
            city=city if city else None,
            state=state if state else None,
            country=country,
            display=location_text,
        )

    async def _extract_jobs_from_page(self, page: Any) -> Tuple[List[JobSummary], int]:
        """
        Extract jobs from LinkedIn search results page.

        Returns:
            Tuple of (list of JobSummary, total count)
        """
        jobs: List[JobSummary] = []
        total_count = 0

        try:
            # Wait for job cards to load
            await self._wait_for_content(page, '.jobs-search__results-list', timeout=15000)

            # Extract total count
            try:
                count_elem = await page.query_selector('.results-context-header__job-count')
                if count_elem:
                    count_text = await self._extract_text(count_elem)
                    # Parse "1,234 results" or "1,234+"
                    count_match = re.search(r'([\d,]+)', count_text)
                    if count_match:
                        total_count = int(count_match.group(1).replace(',', ''))
            except Exception as e:
                self.logger.debug(f"Could not extract total count: {e}")

            # Find job cards
            job_cards = await page.query_selector_all('.jobs-search__results-list > li')

            if not job_cards:
                # Try alternative selector
                job_cards = await page.query_selector_all('.job-search-card')

            if not job_cards:
                self.logger.warning("No job cards found on page")
                return [], total_count

            self.logger.debug(f"Found {len(job_cards)} job cards")

            for card in job_cards:
                try:
                    job = await self._extract_job_from_card(card)
                    if job:
                        jobs.append(job)
                except Exception as e:
                    self.logger.debug(f"Failed to extract job from card: {e}")

            return jobs, total_count

        except Exception as e:
            self.logger.error(f"Error extracting jobs: {e}")
            return [], 0

    async def _extract_job_from_card(self, card: Any) -> Optional[JobSummary]:
        """Extract job data from a single job card element."""
        try:
            # Extract title and URL
            title_elem = await card.query_selector('.base-search-card__title, .job-search-card__title, h3')
            title = await self._extract_text(title_elem) if title_elem else "Unknown"

            # Get job URL
            link_elem = await card.query_selector('a.base-card__full-link, a.base-search-card__full-link, a[href*="/jobs/view/"]')
            job_url = ""
            if link_elem:
                job_url = await self._extract_attribute(link_elem, 'href')

            # Extract company name
            company_elem = await card.query_selector('.base-search-card__subtitle, .job-search-card__subtitle, h4 a')
            company = await self._extract_text(company_elem) if company_elem else "Unknown"

            # Extract location
            location_elem = await card.query_selector('.job-search-card__location, .base-search-card__metadata span')
            location_text = await self._extract_text(location_elem) if location_elem else ""

            # Extract posted date
            date_elem = await card.query_selector('.job-search-card__listdate, time')
            date_text = ""
            if date_elem:
                date_text = await self._extract_attribute(date_elem, 'datetime')
                if not date_text:
                    date_text = await self._extract_text(date_elem)

            # Check for Easy Apply badge
            easy_apply_elem = await card.query_selector('.job-search-card__easy-apply-label')
            easy_apply = easy_apply_elem is not None

            # Generate job ID
            job_id = self._generate_job_id(job_url, title, company)

            # Parse data
            location = self._parse_location(location_text)
            posted_date = self._parse_posted_date(date_text)
            is_remote = 'remote' in location_text.lower()

            job_summary = JobSummary(
                id=job_id,
                title=title,
                company_name=company,
                location=location,
                posted_date=posted_date,
                detail_url=job_url,
                is_remote=is_remote,
                easy_apply=easy_apply,
                source="linkedin",
            )

            return job_summary

        except Exception as e:
            self.logger.debug(f"Error extracting job from card: {e}")
            return None

    def _is_masked(self, text: str) -> bool:
        """Check if text contains asterisks (masked/redacted data)."""
        if not text:
            return True
        # If more than 30% of the text is asterisks, consider it masked
        asterisk_count = text.count('*')
        return asterisk_count > len(text) * 0.3

    async def _extract_json_ld(self, page: Any) -> Optional[Dict[str, Any]]:
        """
        Extract JSON-LD structured data from the page.

        LinkedIn includes JobPosting schema.org data in script tags
        which often has unmasked information.

        Returns:
            Dict with job data or None if not found
        """
        try:
            # Find all JSON-LD script tags
            scripts = await page.query_selector_all('script[type="application/ld+json"]')

            for script in scripts:
                try:
                    # Use text_content() for script tags, not inner_text()
                    content = await script.text_content()
                    if not content:
                        continue

                    data = json.loads(content)

                    # Handle array format
                    if isinstance(data, list):
                        for item in data:
                            if isinstance(item, dict) and item.get("@type") == "JobPosting":
                                return item
                    # Handle direct object
                    elif isinstance(data, dict):
                        if data.get("@type") == "JobPosting":
                            return data
                        # Check for nested graph format
                        if "@graph" in data:
                            for item in data["@graph"]:
                                if isinstance(item, dict) and item.get("@type") == "JobPosting":
                                    return item

                except json.JSONDecodeError:
                    continue
                except Exception as e:
                    self.logger.debug(f"Error parsing JSON-LD: {e}")
                    continue

            return None

        except Exception as e:
            self.logger.debug(f"Error extracting JSON-LD: {e}")
            return None

    def _parse_json_ld_job(self, json_ld: Dict[str, Any]) -> Dict[str, Any]:
        """
        Parse JobPosting JSON-LD data into a standardized format.

        Args:
            json_ld: JSON-LD JobPosting data

        Returns:
            Dict with parsed job data
        """
        result = {}

        # Title
        result["title"] = json_ld.get("title", "")

        # Company/Organization
        hiring_org = json_ld.get("hiringOrganization", {})
        if isinstance(hiring_org, dict):
            result["company_name"] = hiring_org.get("name", "")
            result["company_logo_url"] = hiring_org.get("logo", "")
        elif isinstance(hiring_org, str):
            result["company_name"] = hiring_org

        # Location
        job_location = json_ld.get("jobLocation", {})
        if isinstance(job_location, dict):
            address = job_location.get("address", {})
            if isinstance(address, dict):
                parts = []
                if address.get("addressLocality"):
                    parts.append(address["addressLocality"])
                if address.get("addressRegion"):
                    parts.append(address["addressRegion"])
                if address.get("addressCountry"):
                    country = address["addressCountry"]
                    if isinstance(country, dict):
                        country = country.get("name", "")
                    parts.append(country)
                result["location"] = ", ".join(filter(None, parts))
            elif isinstance(address, str):
                result["location"] = address
        elif isinstance(job_location, list) and job_location:
            # Multiple locations - take the first one
            first_loc = job_location[0]
            if isinstance(first_loc, dict):
                address = first_loc.get("address", {})
                if isinstance(address, dict):
                    parts = []
                    if address.get("addressLocality"):
                        parts.append(address["addressLocality"])
                    if address.get("addressRegion"):
                        parts.append(address["addressRegion"])
                    result["location"] = ", ".join(filter(None, parts))

        # Description
        result["description"] = json_ld.get("description", "")

        # Employment type
        emp_type = json_ld.get("employmentType", "")
        if isinstance(emp_type, list):
            emp_type = emp_type[0] if emp_type else ""
        result["employment_type"] = emp_type

        # Salary
        base_salary = json_ld.get("baseSalary", {})
        if isinstance(base_salary, dict):
            value = base_salary.get("value", {})
            if isinstance(value, dict):
                min_val = value.get("minValue")
                max_val = value.get("maxValue")
                currency = base_salary.get("currency", "USD")
                if min_val or max_val:
                    if min_val and max_val:
                        result["salary"] = f"${min_val:,.0f} - ${max_val:,.0f}"
                    elif min_val:
                        result["salary"] = f"${min_val:,.0f}+"
                    else:
                        result["salary"] = f"Up to ${max_val:,.0f}"

        # Posted date
        result["posted_date"] = json_ld.get("datePosted", "")

        # Valid through / expiry
        result["valid_through"] = json_ld.get("validThrough", "")

        # Remote/work location type
        job_location_type = json_ld.get("jobLocationType", "")
        result["is_remote"] = "TELECOMMUTE" in str(job_location_type).upper()

        # Direct apply URL
        result["apply_url"] = json_ld.get("directApply", json_ld.get("url", ""))

        return result

    async def _extract_job_detail(self, page: Any, job: JobSummary) -> Optional[JobDetail]:
        """
        Extract full job details from the job page.

        Args:
            page: Playwright page object
            job: JobSummary with basic info

        Returns:
            JobDetail with full information
        """
        try:
            # Wait for job description to load
            await self._wait_for_content(page, '.description__text, .show-more-less-html', timeout=15000)

            # First, try to extract from JSON-LD structured data (more reliable, unmasked)
            json_ld_parsed = {}
            try:
                # Add timeout to prevent hanging
                json_ld_data = await asyncio.wait_for(
                    self._extract_json_ld(page),
                    timeout=5.0
                )
                if json_ld_data:
                    json_ld_parsed = self._parse_json_ld_job(json_ld_data)
                    self.logger.debug(f"Found JSON-LD data: title={json_ld_parsed.get('title', 'N/A')}, company={json_ld_parsed.get('company_name', 'N/A')}")
            except asyncio.TimeoutError:
                self.logger.debug("JSON-LD extraction timed out, continuing with DOM extraction")
            except Exception as e:
                self.logger.debug(f"JSON-LD extraction failed: {e}, continuing with DOM extraction")

            # Use JSON-LD data if available and not masked, otherwise fall back to input/DOM extraction
            title = job.title
            if json_ld_parsed.get("title") and not self._is_masked(json_ld_parsed["title"]):
                title = json_ld_parsed["title"]
                self.logger.debug(f"Using JSON-LD title: {title}")
            elif self._is_masked(title):
                # Try DOM extraction as fallback
                try:
                    title_selectors = [
                        '.top-card-layout__title',
                        '.jobs-unified-top-card__job-title',
                        'h1.topcard__title',
                        'h1',
                    ]
                    for selector in title_selectors:
                        title_elem = await page.query_selector(selector)
                        if title_elem:
                            extracted_title = await self._extract_text(title_elem)
                            if extracted_title and not self._is_masked(extracted_title):
                                title = extracted_title
                                self.logger.debug(f"Extracted title from DOM: {title}")
                                break
                except Exception as e:
                    self.logger.debug(f"Could not extract title from DOM: {e}")

            # Company name
            company_name = job.company_name
            if json_ld_parsed.get("company_name") and not self._is_masked(json_ld_parsed["company_name"]):
                company_name = json_ld_parsed["company_name"]
                self.logger.debug(f"Using JSON-LD company: {company_name}")
            elif self._is_masked(company_name):
                try:
                    company_selectors = [
                        '.top-card-layout__second-subline a',
                        '.jobs-unified-top-card__company-name a',
                        '.topcard__org-name-link',
                        '.top-card-layout__card a[data-tracking-control-name="public_jobs_topcard-org-name"]',
                    ]
                    for selector in company_selectors:
                        company_elem = await page.query_selector(selector)
                        if company_elem:
                            extracted_company = await self._extract_text(company_elem)
                            if extracted_company and not self._is_masked(extracted_company):
                                company_name = extracted_company
                                self.logger.debug(f"Extracted company from DOM: {company_name}")
                                break
                except Exception as e:
                    self.logger.debug(f"Could not extract company from DOM: {e}")

            # Location
            location = job.location
            location_display = location.display if location else ""
            if json_ld_parsed.get("location") and not self._is_masked(json_ld_parsed["location"]):
                location = self._parse_location(json_ld_parsed["location"])
                self.logger.debug(f"Using JSON-LD location: {json_ld_parsed['location']}")
            elif self._is_masked(location_display):
                try:
                    location_selectors = [
                        '.top-card-layout__second-subline .topcard__flavor--bullet',
                        '.jobs-unified-top-card__bullet',
                        '.topcard__flavor.topcard__flavor--bullet',
                        '.top-card-layout__second-subline span.topcard__flavor:not(a)',
                    ]
                    for selector in location_selectors:
                        location_elem = await page.query_selector(selector)
                        if location_elem:
                            extracted_location = await self._extract_text(location_elem)
                            if extracted_location and not self._is_masked(extracted_location):
                                location = self._parse_location(extracted_location)
                                self.logger.debug(f"Extracted location from DOM: {extracted_location}")
                                break
                except Exception as e:
                    self.logger.debug(f"Could not extract location from DOM: {e}")

            # Extract description - prefer DOM extraction for full HTML content
            description = ""
            desc_elem = await page.query_selector('.description__text, .show-more-less-html__markup')
            if desc_elem:
                description = await self._extract_text(desc_elem)

            # Try to expand "Show more" if present
            try:
                show_more = await page.query_selector('.show-more-less-html__button--more')
                if show_more:
                    await show_more.click()
                    await self._human_delay(0.5, 1.0)
                    desc_elem = await page.query_selector('.show-more-less-html__markup')
                    if desc_elem:
                        description = await self._extract_text(desc_elem)
            except Exception:
                pass

            # If DOM extraction failed, try JSON-LD description
            if not description and json_ld_parsed.get("description"):
                description = json_ld_parsed["description"]
                self.logger.debug("Using JSON-LD description")

            # Extract skills (LinkedIn sometimes shows them)
            skills: List[str] = []
            try:
                skill_elems = await page.query_selector_all('.job-details-skill-match-status-list__skill')
                for skill_elem in skill_elems:
                    skill = await self._extract_text(skill_elem)
                    if skill:
                        skills.append(skill)
            except Exception:
                pass

            # If no skills found, extract from description
            if not skills:
                skills = self._extract_skills_from_text(description)

            # Extract employment type - prefer JSON-LD, then DOM
            employment_type = json_ld_parsed.get("employment_type")
            if not employment_type:
                try:
                    criteria_list = await page.query_selector_all('.description__job-criteria-item')
                    for item in criteria_list:
                        header = await item.query_selector('.description__job-criteria-subheader')
                        if header:
                            header_text = await self._extract_text(header)
                            if 'employment type' in header_text.lower():
                                value_elem = await item.query_selector('.description__job-criteria-text')
                                if value_elem:
                                    employment_type = await self._extract_text(value_elem)
                                    break
                except Exception:
                    pass

            # Extract salary if available - prefer JSON-LD
            salary = None
            if json_ld_parsed.get("salary"):
                salary = JobSalary(display=json_ld_parsed["salary"])
            else:
                try:
                    salary_elem = await page.query_selector('.salary-main-rail__min-max, .compensation__salary')
                    if salary_elem:
                        salary_text = await self._extract_text(salary_elem)
                        salary = JobSalary(display=salary_text)
                except Exception:
                    pass

            # Check for remote - use JSON-LD if available
            is_remote = json_ld_parsed.get("is_remote", False) or job.is_remote
            if location and location.display:
                if 'remote' in location.display.lower():
                    is_remote = True

            job_detail = JobDetail(
                id=job.id,
                title=title,
                company_name=company_name,
                location=location,
                posted_date=job.posted_date,
                salary=salary or job.salary,
                employment_type=employment_type or job.employment_type,
                is_remote=is_remote,
                detail_url=job.detail_url,
                description=description,
                skills=skills,
                requirements=[],
                benefits=[],
                workplace_types=[],
                easy_apply=job.easy_apply,
                is_featured=job.is_featured,
                scraped_at=datetime.utcnow(),
                source="linkedin",
            )

            return job_detail

        except Exception as e:
            self.logger.error(f"Error extracting job detail: {e}")
            return None

    def _extract_skills_from_text(self, text: str) -> List[str]:
        """Extract skills from job description using keyword matching."""
        if not text:
            return []

        skill_keywords = [
            "Python", "JavaScript", "TypeScript", "Java", "C++", "C#", "Go", "Rust",
            "React", "Angular", "Vue", "Node.js", "Django", "Flask", "FastAPI",
            "SQL", "PostgreSQL", "MySQL", "MongoDB", "Redis", "Elasticsearch",
            "AWS", "Azure", "GCP", "Docker", "Kubernetes", "Terraform",
            "Git", "CI/CD", "Jenkins", "GitHub Actions",
            "Machine Learning", "AI", "Deep Learning", "TensorFlow", "PyTorch",
            "REST", "GraphQL", "API", "Microservices",
            "Agile", "Scrum", "Jira", "Linux", "Windows",
        ]

        text_lower = text.lower()
        found_skills = []

        for skill in skill_keywords:
            if skill.lower() in text_lower:
                found_skills.append(skill)

        return found_skills[:15]
