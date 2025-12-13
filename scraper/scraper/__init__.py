"""Scraper module."""
from .schema import JobSummary, JobDetail, ScrapeResult, ScrapeStats
from .dice_api import DiceAPIClient
from .dice_browser import DiceBrowserClient, AdaptiveRateLimiter
from .orchestrator import Orchestrator
from .proxy_manager import ProxyManager
from .selector_finder import SelectorConfig, AdaptiveSelectorFinder, validate_job_data

__all__ = [
    # Data models
    "JobSummary",
    "JobDetail",
    "ScrapeResult",
    "ScrapeStats",
    # Clients
    "DiceAPIClient",
    "DiceBrowserClient",
    # Orchestrator
    "Orchestrator",
    # Support classes
    "ProxyManager",
    "SelectorConfig",
    "AdaptiveSelectorFinder",
    "AdaptiveRateLimiter",
    "validate_job_data",
]
