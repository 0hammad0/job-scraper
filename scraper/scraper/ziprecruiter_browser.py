"""
Browser-based scraper for ZipRecruiter Jobs using Playwright.
Handles JavaScript-rendered content with stealth mode.
"""

import hashlib
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import urlencode

from .base_browser import BaseBrowserClient, AdaptiveRateLimiter
from .proxy_manager import ProxyManager
from .schema import JobDetail, JobLocation, JobSalary, JobSummary


class ZipRecruiterBrowserClient(BaseBrowserClient):
    """
    Browser-based scraper for ZipRecruiter Jobs.

    Features:
    - Anonymous scraping (no login required)
    - Stealth mode to avoid detection
    - AI-powered job matching results
    - US and Canada focused
    """

    BASE_URL = "https://www.ziprecruiter.com/jobs-search"
    SOURCE_NAME = "ziprecruiter"
    PAGE_SIZE = 20  # ZipRecruiter shows ~20 jobs per page

    def __init__(
        self,
        headless: bool = True,
        proxy_manager: Optional[ProxyManager] = None,
        rate_limiter: Optional[AdaptiveRateLimiter] = None,
    ):
        if rate_limiter is None:
            rate_limiter = AdaptiveRateLimiter(
                base_delay=2.0,
                min_delay=1.5,
                max_delay=45.0
            )
        super().__init__(headless, proxy_manager, rate_limiter)

    def _build_search_url(self, query: str, page_num: int, filters: Optional[Dict[str, Any]] = None) -> str:
        """
        Build ZipRecruiter search URL.

        Args:
            query: Search query
            page_num: Page number
            filters: Optional filters

        Returns:
            Full search URL
        """
        params = {
            'search': query,
            'page': page_num,
        }

        if filters:
            # Location
            if filters.get('location'):
                params['location'] = filters['location']

            # Radius (in miles)
            if filters.get('radius'):
                params['radius'] = filters['radius']

            # Posted date (days parameter)
            posted_date = filters.get('postedDate', '')
            if posted_date == '24h':
                params['days'] = '1'
            elif posted_date == '3d':
                params['days'] = '3'
            elif posted_date == '7d':
                params['days'] = '7'
            elif posted_date == '30d':
                params['days'] = '30'

            # Job type / employment
            emp_type = filters.get('employmentType', '')
            if emp_type == 'fulltime':
                params['employment_type'] = 'full_time'
            elif emp_type == 'parttime':
                params['employment_type'] = 'part_time'
            elif emp_type == 'contract':
                params['employment_type'] = 'contractor'
            elif emp_type == 'temporary':
                params['employment_type'] = 'temporary'

            # Remote
            if filters.get('workType') == 'remote':
                params['remote'] = '1'

        return f"{self.BASE_URL}?{urlencode(params)}"

    def _generate_job_id(self, job_key: str, title: str, company: str) -> str:
        """Generate a unique job ID."""
        if job_key:
            return f"ziprecruiter_{job_key}"
        unique_str = f"{title}-{company}-ziprecruiter"
        return hashlib.md5(unique_str.encode()).hexdigest()[:16]

    def _parse_posted_date(self, date_text: str) -> Optional[datetime]:
        """Parse ZipRecruiter's posted date format."""
        if not date_text:
            return None

        date_text = date_text.lower().strip()
        now = datetime.utcnow()

        try:
            if 'just posted' in date_text or 'today' in date_text:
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
        """Parse location string."""
        if not location_text:
            return JobLocation()

        location_text = location_text.strip()
        is_remote = 'remote' in location_text.lower()

        # Clean up
        clean_location = location_text.replace('(Remote)', '').replace('Remote', '').strip()
        parts = [p.strip() for p in clean_location.split(',') if p.strip()]

        city = parts[0] if parts else None
        state = parts[1] if len(parts) > 1 else None
        country = 'US'  # ZipRecruiter is US/Canada focused

        return JobLocation(
            city=city,
            state=state,
            country=country,
            display=location_text,
        )

    def _parse_salary(self, salary_text: str) -> Optional[JobSalary]:
        """Parse ZipRecruiter salary format."""
        if not salary_text:
            return None

        try:
            # Extract numbers
            amounts = re.findall(r'\$?([\d,]+)', salary_text)
            amounts = [float(a.replace(',', '')) for a in amounts if a]

            if not amounts:
                return JobSalary(display=salary_text)

            min_amount = amounts[0] if amounts else None
            max_amount = amounts[1] if len(amounts) > 1 else None

            # Determine period
            period = 'yearly'
            salary_lower = salary_text.lower()
            if 'hour' in salary_lower or '/hr' in salary_lower:
                period = 'hourly'
            elif 'month' in salary_lower:
                period = 'monthly'
            elif 'week' in salary_lower:
                period = 'weekly'

            return JobSalary(
                min_amount=min_amount,
                max_amount=max_amount,
                period=period,
                display=salary_text,
            )
        except Exception:
            return JobSalary(display=salary_text)

    async def _extract_jobs_from_page(self, page: Any) -> Tuple[List[JobSummary], int]:
        """
        Extract jobs from ZipRecruiter search results.

        Returns:
            Tuple of (list of JobSummary, total count)
        """
        jobs: List[JobSummary] = []
        total_count = 0

        try:
            # Wait for page to load - try multiple selectors
            content_selectors = [
                '[data-testid="job-card"]',
                '.job_result_card',
                '.jobList article',
                'article.job-listing',
                '[class*="JobCard"]',
                '.jobs-list li',
            ]

            content_found = False
            for selector in content_selectors:
                if await self._wait_for_content(page, selector, timeout=5000):
                    content_found = True
                    self.logger.debug(f"Found content with selector: {selector}")
                    break

            if not content_found:
                # Log page content for debugging
                self.logger.warning("No standard job selectors found, trying generic approach")

            # Extract total count - try multiple selectors
            count_selectors = [
                '[data-testid="job-count"]',
                '.job_count',
                '.job-results-count',
                'h1[class*="count"]',
                '[class*="resultsCount"]',
            ]
            for selector in count_selectors:
                try:
                    count_elem = await page.query_selector(selector)
                    if count_elem:
                        count_text = await self._extract_text(count_elem)
                        count_match = re.search(r'([\d,]+)', count_text)
                        if count_match:
                            total_count = int(count_match.group(1).replace(',', ''))
                            break
                except Exception:
                    pass

            # Find job cards - try multiple selectors in order of likelihood
            job_card_selectors = [
                '[data-testid="job-card"]',
                'article[class*="job"]',
                '.job_result_card',
                '.jobList article',
                'li[class*="job"]',
                '.jobs-list > li',
                '[class*="JobCard"]',
                '[class*="job-card"]',
                'div[data-job-id]',
                'article[data-job-id]',
            ]

            job_cards = []
            for selector in job_card_selectors:
                job_cards = await page.query_selector_all(selector)
                if job_cards:
                    self.logger.debug(f"Found {len(job_cards)} cards with selector: {selector}")
                    break

            if not job_cards:
                self.logger.warning("No job cards found on page")
                # Try to get page title/URL for debugging
                try:
                    title = await page.title()
                    url = page.url
                    self.logger.warning(f"Page title: {title}, URL: {url}")
                except:
                    pass
                return [], total_count

            self.logger.info(f"Found {len(job_cards)} job cards")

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
        """Extract job data from a ZipRecruiter job card."""
        try:
            # Get job ID from multiple possible attributes
            job_key = None
            for attr in ['data-job-id', 'data-id', 'data-testid', 'id']:
                job_key = await self._extract_attribute(card, attr)
                if job_key:
                    break

            # Extract title - try multiple selectors
            title_selectors = [
                '[data-testid="job-title"]',
                '.job_title',
                '.job-title',
                'h2 a',
                'h2',
                '.jobTitle',
                'a[class*="title"]',
                '[class*="JobTitle"]',
            ]
            title = "Unknown"
            for selector in title_selectors:
                title_elem = await card.query_selector(selector)
                if title_elem:
                    title = await self._extract_text(title_elem)
                    if title and title != "Unknown":
                        break

            # Extract company - try multiple selectors
            company_selectors = [
                '[data-testid="company-name"]',
                '.hiring_company',
                '.company-name',
                '.t_org_link',
                'a[data-company]',
                '[class*="company"]',
                '[class*="Company"]',
            ]
            company = "Unknown"
            for selector in company_selectors:
                company_elem = await card.query_selector(selector)
                if company_elem:
                    company = await self._extract_text(company_elem)
                    if company and company != "Unknown":
                        break

            # Extract location - try multiple selectors
            location_selectors = [
                '[data-testid="location"]',
                '.job_location',
                '.location',
                '.job_loc',
                '.t_location_link',
                '[class*="location"]',
                '[class*="Location"]',
            ]
            location_text = ""
            for selector in location_selectors:
                location_elem = await card.query_selector(selector)
                if location_elem:
                    location_text = await self._extract_text(location_elem)
                    if location_text:
                        break

            # Extract salary - try multiple selectors
            salary_selectors = [
                '[data-testid="salary"]',
                '.job_salary',
                '.salary',
                '.compensation',
                '[class*="salary"]',
                '[class*="Salary"]',
            ]
            salary_text = ""
            for selector in salary_selectors:
                salary_elem = await card.query_selector(selector)
                if salary_elem:
                    salary_text = await self._extract_text(salary_elem)
                    if salary_text and '$' in salary_text:
                        break

            # Extract posted date
            date_selectors = [
                '[data-testid="posted-date"]',
                '.job_posted',
                '.posted-date',
                'time',
                '.days_posted',
                '[class*="posted"]',
                '[class*="date"]',
            ]
            date_text = ""
            for selector in date_selectors:
                date_elem = await card.query_selector(selector)
                if date_elem:
                    date_text = await self._extract_text(date_elem)
                    if date_text:
                        break

            # Get job URL - try multiple approaches
            job_url = ""
            link_selectors = [
                'a[href*="/job/"]',
                'a[href*="/jobs/"]',
                'a.job_link',
                'h2 a',
                'a[class*="title"]',
                'a',
            ]
            for selector in link_selectors:
                link_elem = await card.query_selector(selector)
                if link_elem:
                    job_url = await self._extract_attribute(link_elem, 'href')
                    if job_url and ('/job/' in job_url or '/jobs/' in job_url):
                        break

            if job_url and not job_url.startswith('http'):
                job_url = f"https://www.ziprecruiter.com{job_url}"

            # Extract snippet/summary
            snippet = ""
            snippet_selectors = ['.job_snippet', '.snippet', 'p', '[class*="description"]']
            for selector in snippet_selectors:
                snippet_elem = await card.query_selector(selector)
                if snippet_elem:
                    snippet = await self._extract_text(snippet_elem)
                    if snippet and len(snippet) > 20:
                        break

            # Check for One-Click Apply
            easy_apply_selectors = ['.quick_apply', '[data-quick-apply]', '.one_click_apply', '[class*="easy"]']
            easy_apply = False
            for selector in easy_apply_selectors:
                easy_apply_elem = await card.query_selector(selector)
                if easy_apply_elem:
                    easy_apply = True
                    break

            # Skip if we couldn't get basic info
            if title == "Unknown" and company == "Unknown":
                self.logger.debug("Skipping card - couldn't extract title or company")
                return None

            # Generate ID
            job_id = self._generate_job_id(job_key, title, company)

            # Parse data
            location = self._parse_location(location_text)
            salary = self._parse_salary(salary_text) if salary_text else None
            posted_date = self._parse_posted_date(date_text)
            is_remote = 'remote' in location_text.lower() if location_text else False

            job_summary = JobSummary(
                id=job_id,
                title=title,
                company_name=company,
                location=location,
                posted_date=posted_date,
                salary=salary,
                detail_url=job_url,
                summary=snippet[:500] if snippet else None,
                is_remote=is_remote,
                easy_apply=easy_apply,
                source="ziprecruiter",
            )

            return job_summary

        except Exception as e:
            self.logger.debug(f"Error extracting job from card: {e}")
            return None

    async def _extract_job_detail(self, page: Any, job: JobSummary) -> Optional[JobDetail]:
        """
        Extract full job details from ZipRecruiter job page.

        Args:
            page: Playwright page object
            job: JobSummary with basic info

        Returns:
            JobDetail with full information
        """
        try:
            # Wait for job description
            await self._wait_for_content(page, '.job_description, .jobDescriptionSection, #job_desc', timeout=15000)

            # Extract description
            description = ""
            desc_elem = await page.query_selector('.job_description, .jobDescriptionSection, #job_desc')
            if desc_elem:
                description = await self._extract_text(desc_elem)

            # Extract employment type
            employment_type = None
            try:
                type_elem = await page.query_selector('.job_type, [data-testid="employment-type"]')
                if type_elem:
                    employment_type = await self._extract_text(type_elem)
            except Exception:
                pass

            # Extract salary from detail page if not in summary
            salary = job.salary
            try:
                salary_elem = await page.query_selector('.job_salary, .salary-range, [data-testid="salary"]')
                if salary_elem:
                    salary_text = await self._extract_text(salary_elem)
                    if salary_text:
                        salary = self._parse_salary(salary_text)
            except Exception:
                pass

            # Extract skills
            skills = self._extract_skills_from_text(description)

            # Extract benefits
            benefits: List[str] = []
            try:
                benefit_elems = await page.query_selector_all('.benefits li, .job_benefits li, [data-testid="benefit"]')
                for elem in benefit_elems[:10]:
                    benefit = await self._extract_text(elem)
                    if benefit:
                        benefits.append(benefit)
            except Exception:
                pass

            # Extract requirements (often in bullet points)
            requirements: List[str] = []
            try:
                req_section = await page.query_selector('.requirements, .qualifications')
                if req_section:
                    req_elems = await req_section.query_selector_all('li')
                    for elem in req_elems[:10]:
                        req = await self._extract_text(elem)
                        if req:
                            requirements.append(req)
            except Exception:
                pass

            job_detail = JobDetail(
                id=job.id,
                title=job.title,
                company_name=job.company_name,
                location=job.location,
                posted_date=job.posted_date,
                salary=salary,
                employment_type=employment_type or job.employment_type,
                is_remote=job.is_remote,
                detail_url=job.detail_url,
                description=description,
                skills=skills,
                requirements=requirements,
                benefits=benefits,
                workplace_types=[],
                easy_apply=job.easy_apply,
                is_featured=job.is_featured,
                scraped_at=datetime.utcnow(),
                source="ziprecruiter",
            )

            return job_detail

        except Exception as e:
            self.logger.error(f"Error extracting job detail: {e}")
            return None

    def _extract_skills_from_text(self, text: str) -> List[str]:
        """Extract skills from job description."""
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
            "Agile", "Scrum", "Jira", "SAP", "Oracle",
        ]

        text_lower = text.lower()
        found_skills = []

        for skill in skill_keywords:
            if skill.lower() in text_lower:
                found_skills.append(skill)

        return found_skills[:15]
