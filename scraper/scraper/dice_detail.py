"""
Dice.com job detail page scraper.
Extracts full job details from individual job pages.
"""

import json
import re
from typing import Any, Dict, List, Optional

from bs4 import BeautifulSoup

from core.http_client import HTTPClient
from core.logger import get_logger

from .schema import JobDetail, JobSummary


class DiceDetailScraper:
    """
    Scraper for individual Dice.com job detail pages.

    Fetches and parses job descriptions, requirements,
    skills, and other detailed information.
    """

    def __init__(self, http_client: HTTPClient):
        """
        Initialize the detail scraper.

        Args:
            http_client: Configured HTTP client instance
        """
        self.client = http_client
        self.logger = get_logger("detail")

    async def fetch_detail(self, job_summary: JobSummary) -> Optional[JobDetail]:
        """
        Fetch full job details for a JobSummary.

        Args:
            job_summary: Basic job info from search results

        Returns:
            JobDetail with full information or None on failure
        """
        html = await self.client.get(job_summary.detail_url)

        if not html:
            self.logger.warning(f"Failed to fetch details for job {job_summary.id}")
            return None

        try:
            return self._parse_detail_page(html, job_summary)
        except Exception as e:
            self.logger.error(f"Detail parse error for {job_summary.id}: {e}")
            return None

    def _parse_detail_page(self, html: str, job_summary: JobSummary) -> JobDetail:
        """
        Parse job detail page HTML.

        Args:
            html: Raw HTML content
            job_summary: Basic job info to extend

        Returns:
            JobDetail with full information
        """
        soup = BeautifulSoup(html, "html.parser")

        # Try to get structured data first
        json_ld = self._extract_json_ld(soup)
        next_data = self._extract_next_data(soup)

        # Extract description
        description = ""
        description_html = ""

        if json_ld and json_ld.get("description"):
            description = json_ld["description"]
        elif next_data:
            description = next_data.get("description", "")

        if not description:
            description, description_html = self._extract_description(soup)

        # Extract skills
        skills = self._extract_skills(soup, next_data)

        # Extract company info
        company_logo = None
        company_profile = None

        if json_ld:
            hiring_org = json_ld.get("hiringOrganization", {})
            company_logo = hiring_org.get("logo")
            if hiring_org.get("url"):
                company_profile = hiring_org["url"]

        if not company_logo:
            logo_elem = soup.find("img", class_=re.compile(r"company.*logo|logo", re.I))
            if logo_elem:
                company_logo = logo_elem.get("src")

        # Extract apply URL
        apply_url = None
        apply_link = soup.find("a", class_=re.compile(r"apply", re.I))
        if apply_link:
            apply_url = apply_link.get("href")
        elif json_ld:
            apply_url = json_ld.get("url")

        # Build JobDetail from summary + new data
        return JobDetail(
            id=job_summary.id,
            title=job_summary.title,
            company_name=job_summary.company_name,
            location=job_summary.location,
            posted_date=job_summary.posted_date,
            salary=job_summary.salary,
            employment_type=job_summary.employment_type,
            employer_type=job_summary.employer_type,
            workplace_types=job_summary.workplace_types,
            is_remote=job_summary.is_remote,
            easy_apply=job_summary.easy_apply,
            is_featured=job_summary.is_featured,
            summary=job_summary.summary,
            detail_url=job_summary.detail_url,
            description=description,
            description_html=description_html,
            skills=skills,
            requirements=self._extract_requirements(soup),
            benefits=self._extract_benefits(soup),
            company_logo_url=company_logo,
            company_profile_url=company_profile,
            apply_url=apply_url
        )

    def _extract_json_ld(self, soup: BeautifulSoup) -> Optional[Dict[str, Any]]:
        """Extract JSON-LD structured data for JobPosting."""
        for script in soup.find_all("script", type="application/ld+json"):
            try:
                data = json.loads(script.string)

                # Handle array of schemas
                if isinstance(data, list):
                    for item in data:
                        if item.get("@type") == "JobPosting":
                            return item
                elif data.get("@type") == "JobPosting":
                    return data

            except (json.JSONDecodeError, TypeError):
                continue

        return None

    def _extract_next_data(self, soup: BeautifulSoup) -> Optional[Dict[str, Any]]:
        """Extract data from __NEXT_DATA__ script."""
        next_data = soup.find("script", id="__NEXT_DATA__")
        if not next_data or not next_data.string:
            return None

        try:
            data = json.loads(next_data.string)
            props = data.get("props", {}).get("pageProps", {})

            # Look for job data in various locations
            return props.get("jobDetail", {}) or props.get("job", {}) or props

        except (json.JSONDecodeError, TypeError):
            return None

    def _extract_description(self, soup: BeautifulSoup) -> tuple:
        """
        Extract job description from HTML elements.

        Returns:
            Tuple of (plain_text, html_content)
        """
        description = ""
        description_html = ""

        # Common description container selectors
        selectors = [
            'div[data-testid="jobDescription"]',
            'div[data-cy="job-description"]',
            'div[class*="job-description"]',
            'div[class*="jobDescription"]',
            'div[class*="description"]',
            'section[class*="description"]',
            '#jobDescription',
            '.job-description',
        ]

        for selector in selectors:
            elem = soup.select_one(selector)
            if elem:
                description_html = str(elem)
                description = elem.get_text(separator="\n", strip=True)

                # Validate we got meaningful content
                if len(description) > 100:
                    return description, description_html

        # Fallback: look for large text blocks
        for div in soup.find_all("div"):
            text = div.get_text(strip=True)
            if len(text) > 500 and len(text) < 20000:
                # Check if it looks like a job description
                keywords = ["responsibilities", "requirements", "qualifications",
                           "experience", "skills", "about", "position"]
                text_lower = text.lower()
                if any(kw in text_lower for kw in keywords):
                    return text, str(div)

        return description, description_html

    def _extract_skills(
        self,
        soup: BeautifulSoup,
        next_data: Optional[Dict] = None
    ) -> List[str]:
        """Extract skills/technologies list."""
        skills = set()

        # From Next.js data
        if next_data:
            skill_list = next_data.get("skills", []) or next_data.get("technologies", [])
            if isinstance(skill_list, list):
                for skill in skill_list:
                    if isinstance(skill, str):
                        skills.add(skill.strip())
                    elif isinstance(skill, dict):
                        skills.add(skill.get("name", "").strip())

        # From HTML elements
        skill_selectors = [
            'div[data-cy="skills"] span',
            'div[class*="skill"] span',
            'div[class*="Skill"] span',
            '.skill-tag',
            '.technology-tag',
            'span[class*="chip"]',
        ]

        for selector in skill_selectors:
            for elem in soup.select(selector):
                skill = elem.get_text(strip=True)
                if skill and len(skill) < 50:
                    skills.add(skill)

        # Look for skills section
        skills_header = soup.find(string=re.compile(r"^Skills?$|^Technologies?$", re.I))
        if skills_header:
            parent = skills_header.find_parent()
            if parent:
                # Get sibling or child list items
                for item in parent.find_all(["li", "span", "a"]):
                    skill = item.get_text(strip=True)
                    if skill and len(skill) < 50 and skill not in ["Skills", "Technologies"]:
                        skills.add(skill)

        return list(skills)

    def _extract_requirements(self, soup: BeautifulSoup) -> List[str]:
        """Extract job requirements."""
        requirements = []

        # Look for requirements section
        req_patterns = [r"requirements?", r"qualifications?", r"what you.ll need"]

        for pattern in req_patterns:
            header = soup.find(string=re.compile(pattern, re.I))
            if header:
                parent = header.find_parent()
                if parent:
                    # Look for list items
                    list_items = parent.find_next("ul")
                    if list_items:
                        for li in list_items.find_all("li"):
                            req = li.get_text(strip=True)
                            if req and len(req) > 10:
                                requirements.append(req)

                    # If no list, look for paragraphs
                    if not requirements:
                        for p in parent.find_all_next("p", limit=5):
                            text = p.get_text(strip=True)
                            if text and len(text) > 20:
                                requirements.append(text)

                if requirements:
                    break

        return requirements[:10]  # Limit to 10 requirements

    def _extract_benefits(self, soup: BeautifulSoup) -> List[str]:
        """Extract job benefits."""
        benefits = []

        # Look for benefits section
        benefit_patterns = [r"benefits?", r"perks?", r"what we offer"]

        for pattern in benefit_patterns:
            header = soup.find(string=re.compile(pattern, re.I))
            if header:
                parent = header.find_parent()
                if parent:
                    list_items = parent.find_next("ul")
                    if list_items:
                        for li in list_items.find_all("li"):
                            benefit = li.get_text(strip=True)
                            if benefit and len(benefit) > 5:
                                benefits.append(benefit)

                if benefits:
                    break

        return benefits[:10]  # Limit to 10 benefits
