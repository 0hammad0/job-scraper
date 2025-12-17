"""
Browser-based scraper for Indeed Jobs using Playwright.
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


class IndeedBrowserClient(BaseBrowserClient):
    """
    Browser-based scraper for Indeed Jobs.

    Features:
    - Anonymous scraping (no login required)
    - Stealth mode to avoid detection
    - Handles JavaScript-rendered content
    - Multi-country support
    """

    SOURCE_NAME = "indeed"
    PAGE_SIZE = 15  # Indeed shows 10-15 jobs per page

    # Country-specific base URLs
    COUNTRY_URLS = {
        'USA': 'https://www.indeed.com/jobs',
        'UK': 'https://uk.indeed.com/jobs',
        'Canada': 'https://ca.indeed.com/jobs',
        'Australia': 'https://au.indeed.com/jobs',
        'Germany': 'https://de.indeed.com/jobs',
    }

    def __init__(
        self,
        headless: bool = True,
        proxy_manager: Optional[ProxyManager] = None,
        rate_limiter: Optional[AdaptiveRateLimiter] = None,
        country: str = 'USA',
    ):
        if rate_limiter is None:
            rate_limiter = AdaptiveRateLimiter(
                base_delay=2.0,
                min_delay=1.5,
                max_delay=45.0
            )
        super().__init__(headless, proxy_manager, rate_limiter)
        self.country = country
        self.BASE_URL = self.COUNTRY_URLS.get(country, self.COUNTRY_URLS['USA'])

    def _build_search_url(self, query: str, page_num: int, filters: Optional[Dict[str, Any]] = None) -> str:
        """
        Build Indeed search URL.

        Args:
            query: Search query
            page_num: Page number (Indeed uses 'start' parameter, 10 jobs per page)
            filters: Optional filters

        Returns:
            Full search URL
        """
        # Indeed uses 'start' parameter (0, 10, 20, etc.)
        start = (page_num - 1) * 10

        params = {
            'q': query,
            'start': start,
        }

        if filters:
            # Location
            if filters.get('location'):
                params['l'] = filters['location']

            # Country override
            if filters.get('country'):
                self.BASE_URL = self.COUNTRY_URLS.get(filters['country'], self.BASE_URL)

            # Posted date (fromage parameter: 1, 3, 7, 14)
            posted_date = filters.get('postedDate', '')
            if posted_date == '24h':
                params['fromage'] = '1'
            elif posted_date == '3d':
                params['fromage'] = '3'
            elif posted_date == '7d':
                params['fromage'] = '7'
            elif posted_date == '30d':
                params['fromage'] = '14'

            # Job type (jt parameter)
            work_type = filters.get('workType', '')
            emp_type = filters.get('employmentType', '')
            if emp_type == 'fulltime' or work_type == 'fulltime':
                params['jt'] = 'fulltime'
            elif emp_type == 'parttime':
                params['jt'] = 'parttime'
            elif emp_type == 'contract':
                params['jt'] = 'contract'
            elif emp_type == 'temporary':
                params['jt'] = 'temporary'
            elif emp_type == 'internship':
                params['jt'] = 'internship'

            # Remote filter
            if filters.get('workType') == 'remote':
                params['remotejob'] = '1'

            # Salary filter (doesn't work well in URL, but try)
            if filters.get('minSalary'):
                params['salary'] = filters['minSalary']

        return f"{self.BASE_URL}?{urlencode(params)}"

    def _generate_job_id(self, job_key: str, title: str, company: str) -> str:
        """Generate a unique job ID."""
        if job_key:
            return f"indeed_{job_key}"
        unique_str = f"{title}-{company}-indeed"
        return hashlib.md5(unique_str.encode()).hexdigest()[:16]

    def _parse_posted_date(self, date_text: str) -> Optional[datetime]:
        """Parse Indeed's posted date format."""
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
                # Handle "Active X days ago" format too
                if 'active' in date_text:
                    days_match = re.search(r'(\d+)', date_text)
                    if days_match:
                        return now - timedelta(days=int(days_match.group(1)))
                weeks = int(re.search(r'(\d+)', date_text).group(1))
                return now - timedelta(weeks=weeks)
            elif 'month' in date_text:
                months = int(re.search(r'(\d+)', date_text).group(1))
                return now - timedelta(days=months * 30)
            elif '+' in date_text:  # "30+ days ago"
                days = int(re.search(r'(\d+)', date_text).group(1))
                return now - timedelta(days=days)
        except (AttributeError, ValueError):
            pass

        return None

    def _parse_location(self, location_text: str) -> JobLocation:
        """Parse location string into JobLocation object."""
        if not location_text:
            return JobLocation()

        location_text = location_text.strip()
        is_remote = 'remote' in location_text.lower()

        # Clean up
        clean_location = location_text.replace('Remote', '').replace('Hybrid', '').strip()

        parts = [p.strip() for p in clean_location.split(',') if p.strip()]

        city = parts[0] if parts else None
        state = parts[1] if len(parts) > 1 else None

        return JobLocation(
            city=city,
            state=state,
            country=self.country,
            display=location_text,
        )

    def _parse_salary(self, salary_text: str) -> Optional[JobSalary]:
        """Parse Indeed salary format."""
        if not salary_text:
            return None

        try:
            # Extract numbers
            amounts = re.findall(r'[\d,]+\.?\d*', salary_text.replace(',', ''))
            amounts = [float(a) for a in amounts if a]

            if not amounts:
                return JobSalary(display=salary_text)

            min_amount = amounts[0] if amounts else None
            max_amount = amounts[1] if len(amounts) > 1 else None

            # Determine period
            period = 'yearly'
            salary_lower = salary_text.lower()
            if 'hour' in salary_lower:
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
        Extract jobs from Indeed search results page.

        Returns:
            Tuple of (list of JobSummary, total count)
        """
        jobs: List[JobSummary] = []
        total_count = 0

        try:
            # Wait for job results - try multiple selectors
            content_selectors = [
                '#mosaic-provider-jobcards',
                '.jobsearch-ResultsList',
                '[data-testid="jobsearch-ResultsList"]',
                '.job_seen_beacon',
                '#resultsCol',
            ]

            content_found = False
            for selector in content_selectors:
                if await self._wait_for_content(page, selector, timeout=5000):
                    content_found = True
                    self.logger.debug(f"Found content with selector: {selector}")
                    break

            if not content_found:
                self.logger.warning("No standard Indeed selectors found")

            # Extract total count - try multiple selectors
            count_selectors = [
                '.jobsearch-JobCountAndSortPane-jobCount span',
                '.jobsearch-JobCountAndSortPane-jobCount',
                '[data-testid="jobsearch-JobCountAndSortPane"]',
                '#searchCountPages',
                '.jobsearch-TotalJobCount span',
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

            # Find job cards - try multiple selectors in order
            job_card_selectors = [
                '.job_seen_beacon',
                '[data-jk]',
                '.jobsearch-SerpJobCard',
                '.resultContent',
                '.slider_container',
                '.tapItem',
                'li[class*="job"]',
                '[data-testid="job-listing"]',
                '.mosaic-provider-jobcards .result',
            ]

            job_cards = []
            for selector in job_card_selectors:
                job_cards = await page.query_selector_all(selector)
                if job_cards:
                    self.logger.debug(f"Found {len(job_cards)} cards with selector: {selector}")
                    break

            if not job_cards:
                self.logger.warning("No job cards found on page")
                # Log page info for debugging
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
        """Extract job data from a single job card."""
        try:
            # Get job key from multiple possible attributes
            job_key = None
            for attr in ['data-jk', 'data-jobid', 'data-job-id', 'id']:
                job_key = await self._extract_attribute(card, attr)
                if job_key:
                    break

            # Extract title - try multiple selectors
            title_selectors = [
                '.jobTitle span',
                'h2.jobTitle a span',
                'a[data-jk] span',
                '.jcs-JobTitle',
                '[data-testid="jobTitle"]',
                'h2 a',
                'h2',
                'a.jobTitle',
            ]
            title = ""
            for selector in title_selectors:
                title_elem = await card.query_selector(selector)
                if title_elem:
                    title = await self._extract_text(title_elem)
                    if title:
                        break
            if not title:
                title = "Unknown"

            # Extract company name - try multiple selectors
            company_selectors = [
                '.companyName',
                '[data-testid="company-name"]',
                '.company',
                '.companyName a',
                '[class*="company"]',
            ]
            company = ""
            for selector in company_selectors:
                company_elem = await card.query_selector(selector)
                if company_elem:
                    company = await self._extract_text(company_elem)
                    if company:
                        break
            if not company:
                company = "Unknown"

            # Extract location - try multiple selectors
            location_selectors = [
                '.companyLocation',
                '[data-testid="text-location"]',
                '.location',
                '.job-location',
                '[class*="location"]',
            ]
            location_text = ""
            for selector in location_selectors:
                location_elem = await card.query_selector(selector)
                if location_elem:
                    location_text = await self._extract_text(location_elem)
                    if location_text:
                        break

            # Extract salary if shown - try multiple selectors
            salary_selectors = [
                '.salary-snippet-container',
                '.metadata.salary-snippet-container',
                '.salaryText',
                '[data-testid="salary"]',
                '[class*="salary"]',
            ]
            salary_text = ""
            for selector in salary_selectors:
                salary_elem = await card.query_selector(selector)
                if salary_elem:
                    salary_text = await self._extract_text(salary_elem)
                    if salary_text and '$' in salary_text:
                        break

            # Extract posted date - try multiple selectors
            date_selectors = [
                '.date',
                '[data-testid="myJobsStateDate"]',
                '.result-footer',
                'span[class*="date"]',
                '[class*="posted"]',
            ]
            date_text = ""
            for selector in date_selectors:
                date_elem = await card.query_selector(selector)
                if date_elem:
                    date_text = await self._extract_text(date_elem)
                    if date_text:
                        break

            # Build job URL
            job_url = ""
            if job_key:
                job_url = f"https://www.indeed.com/viewjob?jk={job_key}"
            else:
                link_selectors = [
                    'a[href*="viewjob"]',
                    'a[href*="rc/clk"]',
                    'h2 a',
                    'a.jcs-JobTitle',
                ]
                for selector in link_selectors:
                    link_elem = await card.query_selector(selector)
                    if link_elem:
                        job_url = await self._extract_attribute(link_elem, 'href')
                        if job_url:
                            break

                if job_url and not job_url.startswith('http'):
                    job_url = f"https://www.indeed.com{job_url}"

            # Check for Easy Apply
            easy_apply_selectors = ['.iaLabel', '.indeedApply', '[class*="easily"]']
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
                is_remote=is_remote,
                easy_apply=easy_apply,
                source="indeed",
            )

            return job_summary

        except Exception as e:
            self.logger.debug(f"Error extracting job from card: {e}")
            return None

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
            # Wait for job description
            await self._wait_for_content(page, '#jobDescriptionText, .jobsearch-jobDescriptionText', timeout=15000)

            # Extract description
            description = ""
            desc_elem = await page.query_selector('#jobDescriptionText, .jobsearch-jobDescriptionText')
            if desc_elem:
                description = await self._extract_text(desc_elem)

            # Extract job details from header
            employment_type = None
            salary = job.salary

            try:
                # Job type
                type_elem = await page.query_selector('[data-testid="jobsearch-JobInfoHeader-employmentType"]')
                if type_elem:
                    employment_type = await self._extract_text(type_elem)

                # Salary from detail page
                salary_elem = await page.query_selector('#salaryInfoAndJobType span, .jobsearch-JobMetadataHeader-item')
                if salary_elem:
                    salary_text = await self._extract_text(salary_elem)
                    if salary_text and '$' in salary_text:
                        salary = self._parse_salary(salary_text)
            except Exception:
                pass

            # Extract skills from description
            skills = self._extract_skills_from_text(description)

            # Extract benefits
            benefits: List[str] = []
            try:
                benefit_elems = await page.query_selector_all('#benefits li, .jobsearch-Benefits li')
                for elem in benefit_elems[:10]:
                    benefit = await self._extract_text(elem)
                    if benefit:
                        benefits.append(benefit)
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
                requirements=[],
                benefits=benefits,
                workplace_types=[],
                easy_apply=job.easy_apply,
                is_featured=job.is_featured,
                scraped_at=datetime.utcnow(),
                source="indeed",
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
            "Agile", "Scrum", "Jira", "Excel", "Salesforce",
        ]

        text_lower = text.lower()
        found_skills = []

        for skill in skill_keywords:
            if skill.lower() in text_lower:
                found_skills.append(skill)

        return found_skills[:15]
