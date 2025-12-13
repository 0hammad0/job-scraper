"""
Adaptive Selector Finder with self-healing capabilities.
Automatically finds working selectors when configured ones fail.
"""

import asyncio
import json
import os
import time
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple, Union

from core.logger import get_logger


@dataclass
class SelectorStats:
    """Statistics for a single selector."""
    successes: int = 0
    failures: int = 0
    last_success: float = 0.0
    last_failure: float = 0.0


class SelectorConfig:
    """
    Manages selector configuration with hot-reload support.

    Features:
    - Load selectors from JSON config file
    - Hot-reload when config file changes
    - Track working selectors
    - Fallback to heuristic selectors
    """

    DEFAULT_CONFIG_PATH = "config/selectors.json"

    def __init__(self, config_path: Optional[str] = None):
        """
        Initialize selector configuration.

        Args:
            config_path: Path to selectors.json config file
        """
        self.logger = get_logger("selector_config")
        self.config_path = Path(config_path or self.DEFAULT_CONFIG_PATH)
        self.config: Dict[str, Any] = {}
        self.last_modified: float = 0.0
        self._working_selectors: Dict[str, str] = {}
        self._selector_stats: Dict[str, SelectorStats] = {}

        self._load_config()

    def _load_config(self) -> None:
        """Load configuration from JSON file."""
        if not self.config_path.exists():
            self.logger.warning(f"Selector config not found: {self.config_path}")
            self._use_default_config()
            return

        try:
            with open(self.config_path, 'r', encoding='utf-8') as f:
                self.config = json.load(f)

            self.last_modified = os.path.getmtime(self.config_path)
            self.logger.info(f"Loaded selector config v{self.config.get('version', 'unknown')}")

        except json.JSONDecodeError as e:
            self.logger.error(f"Invalid JSON in selector config: {e}")
            self._use_default_config()
        except Exception as e:
            self.logger.error(f"Failed to load selector config: {e}")
            self._use_default_config()

    def _use_default_config(self) -> None:
        """Use default hardcoded selectors as fallback."""
        self.config = {
            "version": "default",
            "search_page": {
                "job_card": ["[data-cy='search-card']", ".search-card", "dhi-search-card"],
                "job_title": ["[data-cy='card-title-link']", "a[href*='/job-detail/']"],
                "company": ["[data-cy='search-result-company-name']", ".company-name"],
                "location": ["[data-cy='search-result-location']", ".location"],
            },
            "detail_page": {
                "description": ["[data-testid='jobDescriptionHtml']", "#jobDescriptionHtml"],
                "skills": [".skill-badge", "[data-cy='skill-chip']"],
            },
            "heuristic_selectors": {
                "job_card_heuristics": ["article", "[class*='job']", "[class*='card']"],
                "minimum_cards_threshold": 3
            }
        }
        self.logger.warning("Using default selector configuration")

    def check_reload(self) -> bool:
        """
        Check if config file has changed and reload if needed.

        Returns:
            True if config was reloaded
        """
        if not self.config_path.exists():
            return False

        try:
            current_mtime = os.path.getmtime(self.config_path)
            if current_mtime > self.last_modified:
                self._load_config()
                # Clear working selectors cache on reload
                self._working_selectors.clear()
                return True
        except Exception as e:
            self.logger.error(f"Error checking config reload: {e}")

        return False

    def get_selectors(self, page_type: str, field_name: str) -> List[str]:
        """
        Get list of selectors for a field, with working selector first.

        Args:
            page_type: 'search_page' or 'detail_page'
            field_name: Name of the field (e.g., 'job_title', 'company')

        Returns:
            List of CSS selectors to try in order
        """
        cache_key = f"{page_type}.{field_name}"

        # If we have a known working selector, put it first
        selectors = []
        if cache_key in self._working_selectors:
            selectors.append(self._working_selectors[cache_key])

        # Add configured selectors
        page_config = self.config.get(page_type, {})
        configured = page_config.get(field_name, [])

        for sel in configured:
            if sel not in selectors:
                selectors.append(sel)

        return selectors

    def get_heuristic_selectors(self, field_type: str = "job_card") -> List[str]:
        """Get heuristic selectors for fallback discovery."""
        heuristics = self.config.get("heuristic_selectors", {})
        return heuristics.get(f"{field_type}_heuristics", [])

    def get_minimum_threshold(self) -> int:
        """Get minimum number of elements to consider a selector valid."""
        heuristics = self.config.get("heuristic_selectors", {})
        return heuristics.get("minimum_cards_threshold", 3)

    def report_success(self, page_type: str, field_name: str, selector: str) -> None:
        """
        Report that a selector worked.

        Args:
            page_type: 'search_page' or 'detail_page'
            field_name: Name of the field
            selector: The selector that worked
        """
        cache_key = f"{page_type}.{field_name}"

        # Update working selector cache
        self._working_selectors[cache_key] = selector

        # Update stats
        if selector not in self._selector_stats:
            self._selector_stats[selector] = SelectorStats()

        stats = self._selector_stats[selector]
        stats.successes += 1
        stats.last_success = time.time()

    def report_failure(self, page_type: str, field_name: str, selector: str) -> None:
        """
        Report that a selector failed.

        Args:
            page_type: 'search_page' or 'detail_page'
            field_name: Name of the field
            selector: The selector that failed
        """
        cache_key = f"{page_type}.{field_name}"

        # Remove from working cache if it's there
        if self._working_selectors.get(cache_key) == selector:
            del self._working_selectors[cache_key]

        # Update stats
        if selector not in self._selector_stats:
            self._selector_stats[selector] = SelectorStats()

        stats = self._selector_stats[selector]
        stats.failures += 1
        stats.last_failure = time.time()

    def get_url_pattern(self, pattern_name: str) -> Optional[str]:
        """Get URL pattern from config."""
        patterns = self.config.get("url_patterns", {})
        return patterns.get(pattern_name)

    def stats(self) -> Dict:
        """Get selector configuration statistics."""
        return {
            "config_version": self.config.get("version", "unknown"),
            "config_path": str(self.config_path),
            "last_modified": datetime.fromtimestamp(self.last_modified).isoformat() if self.last_modified else None,
            "working_selectors_cached": len(self._working_selectors),
            "selectors_tracked": len(self._selector_stats)
        }


class AdaptiveSelectorFinder:
    """
    Adaptive selector finder that can discover working selectors automatically.

    Features:
    - Try configured selectors in order
    - Fall back to heuristic discovery
    - Learn and remember working selectors
    - Detect DOM structure changes
    """

    def __init__(self, config: Optional[SelectorConfig] = None):
        """
        Initialize adaptive selector finder.

        Args:
            config: SelectorConfig instance (creates one if not provided)
        """
        self.logger = get_logger("selector_finder")
        self.config = config or SelectorConfig()
        self._dom_fingerprint: Optional[str] = None

    async def find_elements_playwright(
        self,
        page: Any,  # playwright Page
        page_type: str,
        field_name: str,
        multiple: bool = False
    ) -> Tuple[Optional[Any], Optional[str]]:
        """
        Find elements using Playwright, trying multiple selectors.

        Args:
            page: Playwright page object
            page_type: 'search_page' or 'detail_page'
            field_name: Name of the field to find
            multiple: Whether to return multiple elements

        Returns:
            Tuple of (element(s), working_selector) or (None, None)
        """
        # Check for config reload
        self.config.check_reload()

        selectors = self.config.get_selectors(page_type, field_name)

        for selector in selectors:
            try:
                if multiple:
                    elements = await page.query_selector_all(selector)
                    if elements:
                        self.config.report_success(page_type, field_name, selector)
                        return elements, selector
                else:
                    element = await page.query_selector(selector)
                    if element:
                        self.config.report_success(page_type, field_name, selector)
                        return element, selector

                self.config.report_failure(page_type, field_name, selector)

            except Exception as e:
                self.logger.debug(f"Selector failed: {selector} - {e}")
                self.config.report_failure(page_type, field_name, selector)

        # Try heuristic selectors for job cards
        if field_name == "job_card":
            return await self._find_with_heuristics_playwright(page, page_type, field_name)

        return None, None

    async def _find_with_heuristics_playwright(
        self,
        page: Any,
        page_type: str,
        field_name: str
    ) -> Tuple[Optional[List], Optional[str]]:
        """
        Try heuristic selectors when configured ones fail.

        Args:
            page: Playwright page object
            page_type: Page type for config
            field_name: Field name for config

        Returns:
            Tuple of (elements, working_selector) or (None, None)
        """
        heuristics = self.config.get_heuristic_selectors(field_name)
        threshold = self.config.get_minimum_threshold()

        for selector in heuristics:
            try:
                elements = await page.query_selector_all(selector)
                if elements and len(elements) >= threshold:
                    self.logger.warning(f"Using heuristic selector for {field_name}: {selector}")
                    self.config.report_success(page_type, field_name, selector)
                    return elements, selector

            except Exception as e:
                self.logger.debug(f"Heuristic selector failed: {selector} - {e}")

        self.logger.error(f"No working selector found for {field_name}")
        return None, None

    def find_elements_selenium(
        self,
        driver: Any,  # selenium WebDriver
        page_type: str,
        field_name: str,
        multiple: bool = False
    ) -> Tuple[Optional[Any], Optional[str]]:
        """
        Find elements using Selenium, trying multiple selectors.

        Args:
            driver: Selenium WebDriver
            page_type: 'search_page' or 'detail_page'
            field_name: Name of the field to find
            multiple: Whether to return multiple elements

        Returns:
            Tuple of (element(s), working_selector) or (None, None)
        """
        from selenium.webdriver.common.by import By

        # Check for config reload
        self.config.check_reload()

        selectors = self.config.get_selectors(page_type, field_name)

        for selector in selectors:
            try:
                if multiple:
                    elements = driver.find_elements(By.CSS_SELECTOR, selector)
                    if elements:
                        self.config.report_success(page_type, field_name, selector)
                        return elements, selector
                else:
                    elements = driver.find_elements(By.CSS_SELECTOR, selector)
                    if elements:
                        self.config.report_success(page_type, field_name, selector)
                        return elements[0], selector

                self.config.report_failure(page_type, field_name, selector)

            except Exception as e:
                self.logger.debug(f"Selector failed: {selector} - {e}")
                self.config.report_failure(page_type, field_name, selector)

        # Try heuristics for job cards
        if field_name == "job_card":
            return self._find_with_heuristics_selenium(driver, page_type, field_name)

        return None, None

    def _find_with_heuristics_selenium(
        self,
        driver: Any,
        page_type: str,
        field_name: str
    ) -> Tuple[Optional[List], Optional[str]]:
        """Try heuristic selectors for Selenium."""
        from selenium.webdriver.common.by import By

        heuristics = self.config.get_heuristic_selectors(field_name)
        threshold = self.config.get_minimum_threshold()

        for selector in heuristics:
            try:
                elements = driver.find_elements(By.CSS_SELECTOR, selector)
                if elements and len(elements) >= threshold:
                    self.logger.warning(f"Using heuristic selector for {field_name}: {selector}")
                    self.config.report_success(page_type, field_name, selector)
                    return elements, selector

            except Exception as e:
                self.logger.debug(f"Heuristic selector failed: {selector} - {e}")

        self.logger.error(f"No working selector found for {field_name}")
        return None, None

    async def extract_text_playwright(
        self,
        element: Any,
        selectors: List[str]
    ) -> Optional[str]:
        """
        Extract text from element trying multiple selectors.

        Args:
            element: Parent element to search within
            selectors: List of selectors to try

        Returns:
            Extracted text or None
        """
        for selector in selectors:
            try:
                child = await element.query_selector(selector)
                if child:
                    text = await child.inner_text()
                    if text and text.strip():
                        return text.strip()
            except Exception:
                continue

        # Try getting text from the element itself
        try:
            text = await element.inner_text()
            if text and text.strip():
                return text.strip()
        except Exception:
            pass

        return None

    def extract_text_selenium(
        self,
        element: Any,
        selectors: List[str]
    ) -> Optional[str]:
        """
        Extract text from element trying multiple selectors (Selenium).

        Args:
            element: Parent element to search within
            selectors: List of selectors to try

        Returns:
            Extracted text or None
        """
        from selenium.webdriver.common.by import By

        for selector in selectors:
            try:
                children = element.find_elements(By.CSS_SELECTOR, selector)
                if children:
                    text = children[0].text
                    if text and text.strip():
                        return text.strip()
            except Exception:
                continue

        # Try getting text from the element itself
        try:
            text = element.text
            if text and text.strip():
                return text.strip()
        except Exception:
            pass

        return None

    async def extract_attribute_playwright(
        self,
        element: Any,
        selectors: List[str],
        attribute: str
    ) -> Optional[str]:
        """
        Extract attribute from element trying multiple selectors.

        Args:
            element: Parent element
            selectors: List of selectors to try
            attribute: Attribute name to extract

        Returns:
            Attribute value or None
        """
        for selector in selectors:
            try:
                child = await element.query_selector(selector)
                if child:
                    value = await child.get_attribute(attribute)
                    if value:
                        return value
            except Exception:
                continue

        # Try the element itself
        try:
            value = await element.get_attribute(attribute)
            if value:
                return value
        except Exception:
            pass

        return None

    def extract_attribute_selenium(
        self,
        element: Any,
        selectors: List[str],
        attribute: str
    ) -> Optional[str]:
        """Extract attribute from element (Selenium version)."""
        from selenium.webdriver.common.by import By

        for selector in selectors:
            try:
                children = element.find_elements(By.CSS_SELECTOR, selector)
                if children:
                    value = children[0].get_attribute(attribute)
                    if value:
                        return value
            except Exception:
                continue

        # Try the element itself
        try:
            value = element.get_attribute(attribute)
            if value:
                return value
        except Exception:
            pass

        return None

    async def check_dom_structure_playwright(self, page: Any) -> bool:
        """
        Check if DOM structure has changed significantly.

        Args:
            page: Playwright page object

        Returns:
            True if DOM structure changed since last check
        """
        try:
            fingerprint = await page.evaluate('''() => {
                const elements = document.querySelectorAll('*');
                return Array.from(elements)
                    .filter(el => el.className && typeof el.className === 'string')
                    .map(el => el.tagName + '.' + (el.className.split(' ')[0] || ''))
                    .slice(0, 100)
                    .join(',');
            }''')

            if self._dom_fingerprint and fingerprint != self._dom_fingerprint:
                self.logger.warning("DOM structure change detected!")
                self._dom_fingerprint = fingerprint
                return True

            self._dom_fingerprint = fingerprint
            return False

        except Exception as e:
            self.logger.error(f"Error checking DOM structure: {e}")
            return False

    def check_dom_structure_selenium(self, driver: Any) -> bool:
        """Check if DOM structure has changed (Selenium version)."""
        try:
            fingerprint = driver.execute_script('''
                const elements = document.querySelectorAll('*');
                return Array.from(elements)
                    .filter(el => el.className && typeof el.className === 'string')
                    .map(el => el.tagName + '.' + (el.className.split(' ')[0] || ''))
                    .slice(0, 100)
                    .join(',');
            ''')

            if self._dom_fingerprint and fingerprint != self._dom_fingerprint:
                self.logger.warning("DOM structure change detected!")
                self._dom_fingerprint = fingerprint
                return True

            self._dom_fingerprint = fingerprint
            return False

        except Exception as e:
            self.logger.error(f"Error checking DOM structure: {e}")
            return False


def validate_job_data(job_data: Dict) -> bool:
    """
    Validate that extracted job data makes sense.

    Args:
        job_data: Dictionary of job data

    Returns:
        True if data is valid
    """
    required_fields = ['id', 'title']

    # Check required fields
    for field in required_fields:
        if not job_data.get(field):
            return False

    # Title sanity check
    title = job_data.get('title', '')
    if len(title) < 3 or len(title) > 300:
        return False

    # URL validation if present
    url = job_data.get('detail_url', '')
    if url and 'dice.com' not in url and not url.startswith('/'):
        return False

    return True
