"""
Abstract base class for job sources.
Defines the interface that all job source implementations must follow.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, Set

from scraper.schema import JobSummary, JobDetail


class SourceType(str, Enum):
    """Supported job source types."""
    DICE = "dice"
    LINKEDIN = "linkedin"
    INDEED = "indeed"
    GLASSDOOR = "glassdoor"
    ZIPRECRUITER = "ziprecruiter"


@dataclass
class FilterConfig:
    """Configuration for a filter option."""
    name: str
    display_name: str
    type: str  # "text", "select", "multiselect", "range", "boolean"
    options: Optional[List[Dict[str, str]]] = None  # For select/multiselect
    default: Any = None
    min_value: Optional[float] = None  # For range
    max_value: Optional[float] = None  # For range


@dataclass
class SourceConfig:
    """Configuration for a job source."""
    id: str
    name: str
    display_name: str
    description: str
    icon: str = ""
    color: str = "#6366f1"  # Default indigo
    supported_filters: List[FilterConfig] = field(default_factory=list)
    requires_browser: bool = False
    max_results: int = 100
    rate_limit_delay: float = 1.0


class JobSource(ABC):
    """
    Abstract base class for job sources.

    All job source implementations must inherit from this class and implement
    the required methods for searching and fetching job details.
    """

    # Class-level configuration
    name: str = ""
    display_name: str = ""
    source_type: SourceType = SourceType.DICE

    def __init__(
        self,
        headless: bool = True,
        proxy_config: Optional[Dict[str, Any]] = None,
        broadcast_callback: Optional[Callable] = None
    ):
        """
        Initialize the job source.

        Args:
            headless: Run browser in headless mode (if applicable)
            proxy_config: Proxy configuration for requests
            broadcast_callback: Callback for broadcasting events
        """
        self.headless = headless
        self.proxy_config = proxy_config or {}
        self.broadcast_callback = broadcast_callback
        self._initialized = False

    @abstractmethod
    async def initialize(self) -> None:
        """Initialize the source (e.g., start browser, setup session)."""
        pass

    @abstractmethod
    async def cleanup(self) -> None:
        """Clean up resources (e.g., close browser, end session)."""
        pass

    @abstractmethod
    async def search_jobs(
        self,
        query: str,
        limit: int = 20,
        filters: Optional[Dict[str, Any]] = None,
        progress_callback: Optional[Callable] = None,
        job_callback: Optional[Callable] = None
    ) -> tuple[List[JobSummary], int]:
        """
        Search for jobs matching the query.

        Args:
            query: Search query (job title, keywords, etc.)
            limit: Maximum number of jobs to return
            filters: Filter options (location, work type, etc.)
            progress_callback: Callback for progress updates (stage, current, total, message)
            job_callback: Callback for each job discovered (job, page_num)

        Returns:
            Tuple of (list of JobSummary objects, total count available)
        """
        pass

    @abstractmethod
    async def fetch_detail(
        self,
        job: JobSummary,
        progress_callback: Optional[Callable] = None
    ) -> Optional[JobDetail]:
        """
        Fetch full details for a job.

        Args:
            job: JobSummary to fetch details for
            progress_callback: Callback for progress updates

        Returns:
            JobDetail with full information, or None if fetch failed
        """
        pass

    @classmethod
    @abstractmethod
    def get_config(cls) -> SourceConfig:
        """Get the source configuration."""
        pass

    @classmethod
    def get_supported_filters(cls) -> List[FilterConfig]:
        """Get the list of supported filters for this source."""
        return cls.get_config().supported_filters

    async def emit_event(self, event_type: str, data: Dict[str, Any]) -> None:
        """Emit an event through the broadcast callback."""
        if self.broadcast_callback:
            try:
                await self.broadcast_callback({
                    "type": event_type,
                    "data": {
                        **data,
                        "source": self.name,
                        "timestamp": datetime.utcnow().isoformat()
                    }
                })
            except Exception:
                pass  # Ignore broadcast errors

    async def __aenter__(self):
        """Async context manager entry."""
        await self.initialize()
        self._initialized = True
        return self

    async def __aexit__(self, exc_type, exc_val, exc_tb):
        """Async context manager exit."""
        await self.cleanup()
        self._initialized = False
        return False

    def __repr__(self) -> str:
        return f"<{self.__class__.__name__}(name={self.name}, initialized={self._initialized})>"
