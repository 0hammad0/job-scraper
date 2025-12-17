"""
Browser-based scraper for Glassdoor Jobs using Playwright.
Handles JavaScript-rendered content with stealth mode.
"""

import hashlib
import re
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote_plus, urlencode

from .base_browser import BaseBrowserClient, AdaptiveRateLimiter
from .proxy_manager import ProxyManager
from .schema import JobDetail, JobLocation, JobSalary, JobSummary


class GlassdoorBrowserClient(BaseBrowserClient):
    """
    Browser-based scraper for Glassdoor Jobs.

    Features:
    - Anonymous scraping (no login required for job search)
    - Stealth mode to avoid detection
    - Company ratings integration
    - Salary estimates
    """

    BASE_URL = "https://www.glassdoor.com/Job/jobs.htm"
    SOURCE_NAME = "glassdoor"
    PAGE_SIZE = 30  # Glassdoor shows ~30 jobs per page

    def __init__(
        self,
        headless: bool = True,
        proxy_manager: Optional[ProxyManager] = None,
        rate_limiter: Optional[AdaptiveRateLimiter] = None,
    ):
        if rate_limiter is None:
            rate_limiter = AdaptiveRateLimiter(
                base_delay=2.5,
                min_delay=2.0,
                max_delay=50.0
            )
        super().__init__(headless, proxy_manager, rate_limiter)

    def _build_search_url(self, query: str, page_num: int, filters: Optional[Dict[str, Any]] = None) -> str:
        """
        Build Glassdoor search URL.

        Args:
            query: Search query
            page_num: Page number
            filters: Optional filters

        Returns:
            Full search URL
        """
        params = {
            'sc.keyword': query,
            'suggestCount': '0',
            'suggestChosen': 'false',
            'clickSource': 'searchBtn',
        }

        # Glassdoor uses IP_ prefix for pagination
        if page_num > 1:
            params['p'] = str(page_num)

        if filters:
            # Location
            if filters.get('location'):
                params['locT'] = 'C'  # City
                params['locKeyword'] = filters['location']

            # Posted date (fromAge parameter)
            posted_date = filters.get('postedDate', '')
            if posted_date == '24h':
                params['fromAge'] = '1'
            elif posted_date == '3d':
                params['fromAge'] = '3'
            elif posted_date == '7d':
                params['fromAge'] = '7'
            elif posted_date == '30d':
                params['fromAge'] = '30'

            # Job type
            work_type = filters.get('workType', '')
            if work_type == 'remote':
                params['remoteWorkType'] = '1'

            # Min salary
            if filters.get('minSalary'):
                params['minSalary'] = filters['minSalary']

        return f"{self.BASE_URL}?{urlencode(params)}"

    def _generate_job_id(self, job_key: str, title: str, company: str) -> str:
        """Generate a unique job ID."""
        if job_key:
            return f"glassdoor_{job_key}"
        unique_str = f"{title}-{company}-glassdoor"
        return hashlib.md5(unique_str.encode()).hexdigest()[:16]

    def _parse_posted_date(self, date_text: str) -> Optional[datetime]:
        """Parse Glassdoor's posted date format."""
        if not date_text:
            return None

        date_text = date_text.lower().strip()
        now = datetime.utcnow()

        try:
            if 'today' in date_text or 'just' in date_text:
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

        # Check for remote
        is_remote = 'remote' in location_text.lower()

        # Clean location text
        clean_location = location_text.replace('(Remote)', '').replace('Remote', '').strip()
        parts = [p.strip() for p in clean_location.split(',') if p.strip()]

        city = parts[0] if parts else None
        state = parts[1] if len(parts) > 1 else None
        country = parts[2] if len(parts) > 2 else 'US'

        return JobLocation(
            city=city,
            state=state,
            country=country,
            display=location_text,
        )

    def _parse_salary(self, salary_text: str) -> Optional[JobSalary]:
        """Parse Glassdoor salary format (often shows estimates)."""
        if not salary_text:
            return None

        try:
            # Remove "Employer est." or similar
            salary_text = re.sub(r'\(.*?\)', '', salary_text).strip()

            # Extract numbers
            amounts = re.findall(r'\$?([\d,]+)K?', salary_text)
            amounts = [float(a.replace(',', '')) for a in amounts if a]

            # Glassdoor often shows amounts in K
            if 'K' in salary_text.upper():
                amounts = [a * 1000 if a < 1000 else a for a in amounts]

            if not amounts:
                return JobSalary(display=salary_text)

            min_amount = amounts[0] if amounts else None
            max_amount = amounts[1] if len(amounts) > 1 else None

            # Determine period
            period = 'yearly'
            if 'hour' in salary_text.lower():
                period = 'hourly'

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
        Extract jobs from Glassdoor search results.

        Returns:
            Tuple of (list of JobSummary, total count)
        """
        jobs: List[JobSummary] = []
        total_count = 0

        try:
            # Wait for job listings with multiple possible selectors
            wait_selectors = [
                '[data-test="jobListing"]',
                '.JobsList_jobListItem__JBBUV',
                '.react-job-listing',
                'li[data-test="job-list-item"]',
                '[class*="JobCard"]',
                '[class*="jobCard"]',
                'article[data-id]',
            ]

            for selector in wait_selectors:
                try:
                    await self._wait_for_content(page, selector, timeout=5000)
                    self.logger.debug(f"Found content with selector: {selector}")
                    break
                except Exception:
                    continue

            # Sometimes Glassdoor shows a modal - try to close it
            try:
                close_selectors = [
                    '[data-test="close-button"]',
                    '.modal_closeIcon__MlXPg',
                    '[class*="CloseButton"]',
                    'button[aria-label="Close"]',
                    '[class*="modal"] button[class*="close"]',
                ]
                for close_sel in close_selectors:
                    close_btn = await page.query_selector(close_sel)
                    if close_btn:
                        await close_btn.click()
                        await self._human_delay(0.3, 0.5)
                        break
            except Exception:
                pass

            # Extract total count with multiple selectors
            count_selectors = [
                '.SearchResultsHeader_jobCount__12dWB',
                '[data-test="search-results-header"]',
                '[class*="jobCount"]',
                '[class*="SearchResults"] [class*="count"]',
                'h1[class*="JobCount"]',
            ]
            for count_sel in count_selectors:
                try:
                    count_elem = await page.query_selector(count_sel)
                    if count_elem:
                        count_text = await self._extract_text(count_elem)
                        count_match = re.search(r'([\d,]+)', count_text)
                        if count_match:
                            total_count = int(count_match.group(1).replace(',', ''))
                            break
                except Exception:
                    continue

            # Find job cards with multiple fallback selectors
            job_card_selectors = [
                '[data-test="jobListing"]',
                '.JobsList_jobListItem__JBBUV',
                '.react-job-listing',
                'li[data-test="job-list-item"]',
                '[class*="JobCard_jobCard"]',
                '[class*="jobCard_wrapper"]',
                'article[data-id]',
                '[data-job-id]',
                'li[class*="JobsList"]',
                '[class*="jl"]',  # Glassdoor often uses short class names
                '.job-search-result',
                'div[data-brandviews]',
            ]

            job_cards = []
            for selector in job_card_selectors:
                try:
                    job_cards = await page.query_selector_all(selector)
                    if job_cards and len(job_cards) > 0:
                        self.logger.debug(f"Found {len(job_cards)} job cards with selector: {selector}")
                        break
                except Exception:
                    continue

            if not job_cards:
                # Try to find any clickable job elements
                self.logger.warning("No job cards found with standard selectors, trying fallback")
                try:
                    # Look for links that contain job-related URLs
                    job_cards = await page.query_selector_all('a[href*="/job-listing/"], a[href*="/partner/"]')
                    if job_cards:
                        self.logger.debug(f"Found {len(job_cards)} job links as fallback")
                except Exception:
                    pass

            if not job_cards:
                self.logger.warning("No job cards found on page")
                return [], total_count

            self.logger.info(f"Found {len(job_cards)} job cards on page")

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
        """Extract job data from a Glassdoor job card."""
        try:
            # Get job ID from data attribute with multiple fallbacks
            job_key = None
            id_attrs = ['data-id', 'data-job-id', 'data-brandviews', 'id']
            for attr in id_attrs:
                job_key = await self._extract_attribute(card, attr)
                if job_key:
                    break

            # Extract title with multiple selectors
            title = "Unknown"
            title_selectors = [
                '[data-test="job-title"]',
                '.JobCard_jobTitle__GLyJ1',
                'a[data-test="job-link"]',
                '[class*="jobTitle"]',
                '[class*="JobTitle"]',
                'a[class*="jobLink"]',
                'h2 a',
                'h3 a',
                '.job-title',
                '[class*="title"] a',
            ]
            for sel in title_selectors:
                try:
                    title_elem = await card.query_selector(sel)
                    if title_elem:
                        title = await self._extract_text(title_elem)
                        if title and title != "Unknown":
                            break
                except Exception:
                    continue

            # Extract company name with multiple selectors
            company = "Unknown"
            company_selectors = [
                '[data-test="employer-short-name"]',
                '.JobCard_companyName__N1YrN',
                '.EmployerProfile_compactEmployerName__9MGcV',
                '[class*="companyName"]',
                '[class*="employerName"]',
                '[class*="company-name"]',
                '.employer-name',
                '[class*="EmployerProfile"]',
                'span[class*="employer"]',
            ]
            for sel in company_selectors:
                try:
                    company_elem = await card.query_selector(sel)
                    if company_elem:
                        company = await self._extract_text(company_elem)
                        if company and company != "Unknown":
                            break
                except Exception:
                    continue

            # Extract location with multiple selectors
            location_text = ""
            location_selectors = [
                '[data-test="job-location"]',
                '.JobCard_location__Ds1fM',
                '[class*="location"]',
                '[class*="Location"]',
                '.job-location',
                'span[class*="loc"]',
            ]
            for sel in location_selectors:
                try:
                    location_elem = await card.query_selector(sel)
                    if location_elem:
                        location_text = await self._extract_text(location_elem)
                        if location_text:
                            break
                except Exception:
                    continue

            # Extract salary with multiple selectors
            salary_text = ""
            salary_selectors = [
                '[data-test="detailSalary"]',
                '.JobCard_salaryEstimate__QpbTW',
                '[class*="salary"]',
                '[class*="Salary"]',
                '[class*="compensation"]',
                '.salary-estimate',
            ]
            for sel in salary_selectors:
                try:
                    salary_elem = await card.query_selector(sel)
                    if salary_elem:
                        salary_text = await self._extract_text(salary_elem)
                        if salary_text:
                            break
                except Exception:
                    continue

            # Extract posted date with multiple selectors
            date_text = ""
            date_selectors = [
                '[data-test="job-age"]',
                '.JobCard_listingAge__KuaxZ',
                '[class*="listingAge"]',
                '[class*="posted"]',
                '[class*="age"]',
                '.job-age',
                'time',
            ]
            for sel in date_selectors:
                try:
                    date_elem = await card.query_selector(sel)
                    if date_elem:
                        date_text = await self._extract_text(date_elem)
                        if date_text:
                            break
                except Exception:
                    continue

            # Get job URL with multiple selectors
            job_url = ""
            link_selectors = [
                'a[data-test="job-link"]',
                'a[href*="/job-listing/"]',
                'a[href*="/partner/"]',
                'a[href*="/Job/"]',
                'a[class*="jobLink"]',
                'a[class*="JobCard"]',
                'h2 a',
                'h3 a',
            ]
            for sel in link_selectors:
                try:
                    link_elem = await card.query_selector(sel)
                    if link_elem:
                        job_url = await self._extract_attribute(link_elem, 'href')
                        if job_url:
                            if not job_url.startswith('http'):
                                job_url = f"https://www.glassdoor.com{job_url}"
                            break
                except Exception:
                    continue

            # If card itself is a link, get href
            if not job_url:
                try:
                    job_url = await self._extract_attribute(card, 'href')
                    if job_url and not job_url.startswith('http'):
                        job_url = f"https://www.glassdoor.com{job_url}"
                except Exception:
                    pass

            # Extract company rating if available
            rating = None
            rating_selectors = [
                '[data-test="rating"]',
                '.JobCard_rating__sltwC',
                '[class*="rating"]',
                '[class*="Rating"]',
            ]
            for sel in rating_selectors:
                try:
                    rating_elem = await card.query_selector(sel)
                    if rating_elem:
                        rating_text = await self._extract_text(rating_elem)
                        rating = float(rating_text)
                        break
                except Exception:
                    continue

            # Check for Easy Apply
            easy_apply = False
            easy_apply_selectors = [
                '[data-test="easy-apply-badge"]',
                '[class*="easyApply"]',
                '[class*="EasyApply"]',
            ]
            for sel in easy_apply_selectors:
                try:
                    easy_apply_elem = await card.query_selector(sel)
                    if easy_apply_elem:
                        easy_apply = True
                        break
                except Exception:
                    continue

            # Skip if we couldn't extract essential data
            if title == "Unknown" and company == "Unknown" and not job_url:
                self.logger.debug("Skipping card: couldn't extract title, company, or URL")
                return None

            # Generate ID
            job_id = self._generate_job_id(job_key, title, company)

            # Parse data
            location = self._parse_location(location_text)
            salary = self._parse_salary(salary_text) if salary_text else None
            posted_date = self._parse_posted_date(date_text)
            is_remote = 'remote' in location_text.lower()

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
                source="glassdoor",
            )

            return job_summary

        except Exception as e:
            self.logger.debug(f"Error extracting job from card: {e}")
            return None

    async def _extract_job_detail(self, page: Any, job: JobSummary) -> Optional[JobDetail]:
        """
        Extract full job details from Glassdoor job page.

        Args:
            page: Playwright page object
            job: JobSummary with basic info

        Returns:
            JobDetail with full information
        """
        try:
            # Wait for job description with multiple selectors
            desc_wait_selectors = [
                '[data-test="jobDescriptionContent"]',
                '.JobDetails_jobDescription__6VeBn',
                '[class*="jobDescription"]',
                '[class*="JobDescription"]',
                '.description',
                '#JobDescriptionContainer',
            ]

            for selector in desc_wait_selectors:
                try:
                    await self._wait_for_content(page, selector, timeout=5000)
                    self.logger.debug(f"Found job description with selector: {selector}")
                    break
                except Exception:
                    continue

            # Try to close any modals
            close_selectors = [
                '[data-test="close-button"]',
                '.modal_closeIcon__MlXPg',
                '[class*="CloseButton"]',
                'button[aria-label="Close"]',
                '[class*="modal"] button[class*="close"]',
            ]
            for close_sel in close_selectors:
                try:
                    close_btn = await page.query_selector(close_sel)
                    if close_btn:
                        await close_btn.click()
                        await self._human_delay(0.3, 0.5)
                        break
                except Exception:
                    continue

            # Extract description with multiple selectors
            description = ""
            desc_selectors = [
                '[data-test="jobDescriptionContent"]',
                '.JobDetails_jobDescription__6VeBn',
                '[class*="jobDescription"]',
                '[class*="JobDescription"]',
                '.description',
                '#JobDescriptionContainer',
                '[class*="descriptionContent"]',
                'div[class*="desc"]',
            ]
            for sel in desc_selectors:
                try:
                    desc_elem = await page.query_selector(sel)
                    if desc_elem:
                        description = await self._extract_text(desc_elem)
                        if description and len(description) > 50:
                            break
                except Exception:
                    continue

            # Extract skills from description
            skills = self._extract_skills_from_text(description)

            # Extract additional details with multiple selectors
            employment_type = None
            type_selectors = [
                '[data-test="job-type"]',
                '[class*="jobType"]',
                '[class*="employmentType"]',
                '[class*="workType"]',
            ]
            for sel in type_selectors:
                try:
                    type_elem = await page.query_selector(sel)
                    if type_elem:
                        employment_type = await self._extract_text(type_elem)
                        if employment_type:
                            break
                except Exception:
                    continue

            # Extract benefits with multiple selectors
            benefits: List[str] = []
            benefit_selectors = [
                '.Benefits_benefitHighlight__aL8Ru',
                '[data-test="benefit"]',
                '[class*="benefit"]',
                '[class*="Benefit"]',
                '[class*="perk"]',
            ]
            for sel in benefit_selectors:
                try:
                    benefit_elems = await page.query_selector_all(sel)
                    for elem in benefit_elems[:10]:
                        benefit = await self._extract_text(elem)
                        if benefit:
                            benefits.append(benefit)
                    if benefits:
                        break
                except Exception:
                    continue

            # Try to re-extract title/company from detail page if masked in search
            detail_title = job.title
            detail_company = job.company_name

            # Re-extract title if it was "Unknown" or masked
            if not detail_title or detail_title == "Unknown":
                title_selectors = [
                    '[data-test="job-title"]',
                    'h1[class*="title"]',
                    '[class*="jobTitle"]',
                    'h1',
                ]
                for sel in title_selectors:
                    try:
                        title_elem = await page.query_selector(sel)
                        if title_elem:
                            detail_title = await self._extract_text(title_elem)
                            if detail_title and detail_title != "Unknown":
                                break
                    except Exception:
                        continue

            # Re-extract company if it was "Unknown" or masked
            if not detail_company or detail_company == "Unknown":
                company_selectors = [
                    '[data-test="employer-name"]',
                    '[class*="companyName"]',
                    '[class*="employerName"]',
                    'a[href*="/Overview/"]',
                ]
                for sel in company_selectors:
                    try:
                        company_elem = await page.query_selector(sel)
                        if company_elem:
                            detail_company = await self._extract_text(company_elem)
                            if detail_company and detail_company != "Unknown":
                                break
                    except Exception:
                        continue

            job_detail = JobDetail(
                id=job.id,
                title=detail_title or job.title,
                company_name=detail_company or job.company_name,
                location=job.location,
                posted_date=job.posted_date,
                salary=job.salary,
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
                source="glassdoor",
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
            "Agile", "Scrum", "Jira", "Figma", "Tableau",
        ]

        text_lower = text.lower()
        found_skills = []

        for skill in skill_keywords:
            if skill.lower() in text_lower:
                found_skills.append(skill)

        return found_skills[:15]
