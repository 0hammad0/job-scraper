"""
Pydantic models for job data validation.
Defines schemas for job listings from Dice.com.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional

from pydantic import BaseModel, Field, field_validator


class WorkplaceType(str, Enum):
    """Workplace arrangement type."""
    REMOTE = "Remote"
    HYBRID = "Hybrid"
    ON_SITE = "On-Site"
    UNKNOWN = "Unknown"


class EmploymentType(str, Enum):
    """Employment type classification."""
    FULL_TIME = "Full-time"
    PART_TIME = "Part-time"
    CONTRACT = "Contract"
    THIRD_PARTY = "Third Party"
    UNKNOWN = "Unknown"


class JobLocation(BaseModel):
    """Job location details."""
    city: Optional[str] = None
    state: Optional[str] = None
    country: str = "US"
    region: Optional[str] = None
    display: Optional[str] = None

    def __str__(self) -> str:
        parts = [p for p in [self.city, self.state, self.country] if p]
        return ", ".join(parts) if parts else "Unknown"


class JobSalary(BaseModel):
    """Salary information for a job."""
    min_amount: Optional[float] = None
    max_amount: Optional[float] = None
    currency: str = "USD"
    period: Optional[str] = None  # "hourly", "yearly", etc.
    display: Optional[str] = None

    def __str__(self) -> str:
        if self.display:
            return self.display
        if self.min_amount and self.max_amount:
            return f"${self.min_amount:,.0f} - ${self.max_amount:,.0f}"
        if self.min_amount:
            return f"${self.min_amount:,.0f}+"
        return "Not specified"


class JobSummary(BaseModel):
    """
    Basic job information from search results.
    Contains essential fields for job listing display.
    """
    id: str = Field(..., description="Unique job identifier")
    title: str = Field(default="Unknown Title")
    company_name: str = Field(default="Unknown Company")
    location: JobLocation = Field(default_factory=JobLocation)
    posted_date: Optional[datetime] = None
    modified_date: Optional[datetime] = None
    salary: Optional[JobSalary] = None
    employment_type: Optional[str] = None
    employer_type: Optional[str] = None
    workplace_types: List[str] = Field(default_factory=list)
    is_remote: bool = False
    easy_apply: bool = False
    is_featured: bool = False
    summary: Optional[str] = None
    detail_url: str = ""
    source: str = Field(default="dice", description="Job source (dice, linkedin, indeed, glassdoor, ziprecruiter)")

    @field_validator("title", mode="before")
    @classmethod
    def clean_title(cls, v: Any) -> str:
        if not v:
            return "Unknown Title"
        return str(v).strip()

    @field_validator("company_name", mode="before")
    @classmethod
    def clean_company(cls, v: Any) -> str:
        if not v:
            return "Unknown Company"
        return str(v).strip()

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for database storage."""
        data = self.model_dump()
        data["location"] = self.location.model_dump() if self.location else {}
        data["salary"] = self.salary.model_dump() if self.salary else None
        return data


class JobDetail(JobSummary):
    """
    Full job details including description.
    Extends JobSummary with additional fields from detail page.
    """
    description: str = ""
    description_html: Optional[str] = None
    skills: List[str] = Field(default_factory=list)
    requirements: List[str] = Field(default_factory=list)
    benefits: List[str] = Field(default_factory=list)
    company_logo_url: Optional[str] = None
    company_profile_url: Optional[str] = None
    apply_url: Optional[str] = None
    scraped_at: datetime = Field(default_factory=datetime.utcnow)

    @field_validator("scraped_at", mode="before")
    @classmethod
    def set_scraped_at(cls, v: Any) -> datetime:
        if v is None:
            return datetime.utcnow()
        if isinstance(v, datetime):
            return v
        return datetime.utcnow()

    @field_validator("description", mode="before")
    @classmethod
    def clean_description(cls, v: Any) -> str:
        if not v:
            return ""
        return str(v).strip()

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for database storage."""
        data = super().to_dict()
        if isinstance(data.get("scraped_at"), datetime):
            data["scraped_at"] = data["scraped_at"].isoformat()
        if isinstance(data.get("posted_date"), datetime):
            data["posted_date"] = data["posted_date"].isoformat()
        if isinstance(data.get("modified_date"), datetime):
            data["modified_date"] = data["modified_date"].isoformat()
        return data


class ScrapeProgress(BaseModel):
    """Real-time scraping progress information."""
    stage: str = "idle"  # idle, searching, fetching_details, saving, complete
    current: int = 0
    total: int = 0
    message: str = ""
    percentage: float = 0.0

    def update(self, current: int, total: int, stage: str, message: str = "") -> None:
        self.current = current
        self.total = total
        self.stage = stage
        self.message = message
        self.percentage = (current / total * 100) if total > 0 else 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "stage": self.stage,
            "current": self.current,
            "total": self.total,
            "message": self.message,
            "percentage": round(self.percentage, 1)
        }


class ScrapeResult(BaseModel):
    """Result summary of a scraping operation."""
    total_found: int = 0
    jobs_scraped: int = 0
    jobs_saved: int = 0
    errors: int = 0
    duration_seconds: float = 0.0
    query: str = ""
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None

    def to_dict(self) -> Dict[str, Any]:
        data = self.model_dump()
        if isinstance(data.get("started_at"), datetime):
            data["started_at"] = data["started_at"].isoformat()
        if isinstance(data.get("completed_at"), datetime):
            data["completed_at"] = data["completed_at"].isoformat()
        return data


class ScrapeStats(BaseModel):
    """Aggregated statistics for the UI."""
    jobs_found: int = 0
    jobs_scraped: int = 0
    jobs_saved: int = 0
    errors: int = 0
    elapsed_seconds: float = 0.0
    requests_per_second: float = 0.0
    success_rate: float = 0.0
    queue_size: int = 0

    def to_dict(self) -> Dict[str, Any]:
        return {
            "found": self.jobs_found,
            "scraped": self.jobs_scraped,
            "saved": self.jobs_saved,
            "errors": self.errors,
            "elapsed": round(self.elapsed_seconds, 1),
            "rps": round(self.requests_per_second, 2),
            "success_rate": round(self.success_rate, 1),
            "queue_size": self.queue_size
        }
