"""
Configuration management using Pydantic Settings.
Loads configuration from environment variables and .env file.
"""

from pathlib import Path
from typing import Optional
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Application settings with environment variable support."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore"
    )

    # MongoDB Configuration
    mongo_uri: str = Field(
        default="mongodb://localhost:27017",
        description="MongoDB connection URI"
    )
    mongo_db: str = Field(
        default="dice_scraper",
        description="MongoDB database name"
    )
    mongo_collection: str = Field(
        default="jobs",
        description="MongoDB collection name"
    )

    # HTTP Client Configuration
    user_agent: str = Field(
        default="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
        description="User-Agent header for HTTP requests"
    )
    request_timeout: int = Field(
        default=30,
        description="HTTP request timeout in seconds"
    )
    max_retries: int = Field(
        default=3,
        description="Maximum retry attempts for failed requests"
    )
    retry_delay: float = Field(
        default=1.0,
        description="Base delay between retries in seconds"
    )

    # Rate Limiting Configuration
    rate_limit_enabled: bool = Field(
        default=True,
        description="Enable rate limiting"
    )
    rate_limit_requests: int = Field(
        default=3,
        description="Number of requests allowed per period"
    )
    rate_limit_period: float = Field(
        default=1.0,
        description="Rate limit period in seconds"
    )

    # Cache Configuration
    cache_enabled: bool = Field(
        default=True,
        description="Enable file-based caching"
    )
    cache_dir: Path = Field(
        default=Path("./cache"),
        description="Directory for cache files"
    )
    cache_ttl_hours: int = Field(
        default=24,
        description="Cache time-to-live in hours"
    )

    # Logging Configuration
    log_level: str = Field(
        default="INFO",
        description="Logging level (DEBUG, INFO, WARNING, ERROR)"
    )
    log_dir: Path = Field(
        default=Path("./logs"),
        description="Directory for log files"
    )
    log_retention_days: int = Field(
        default=7,
        description="Number of days to retain log files"
    )

    # Scraper Configuration
    concurrent_requests: int = Field(
        default=5,
        description="Number of concurrent detail fetch requests"
    )
    page_size: int = Field(
        default=20,
        description="Number of jobs per search page"
    )

    # API Configuration
    api_host: str = Field(
        default="0.0.0.0",
        description="API server host"
    )
    api_port: int = Field(
        default=8000,
        description="API server port"
    )

    def ensure_directories(self) -> None:
        """Create necessary directories if they don't exist."""
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.log_dir.mkdir(parents=True, exist_ok=True)


# Global settings instance (singleton)
_settings: Optional[Settings] = None


def get_settings() -> Settings:
    """Get the global settings instance (singleton pattern)."""
    global _settings
    if _settings is None:
        _settings = Settings()
        _settings.ensure_directories()
    return _settings
