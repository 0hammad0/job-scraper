"""
File-based cache with SHA256 hashed keys and TTL support.
Stores cached responses to avoid redundant HTTP requests.
"""

import hashlib
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Optional

from .logger import get_logger


class FileCache:
    """File-based cache with hashed keys and TTL expiration."""

    def __init__(
        self,
        cache_dir: Path,
        ttl_hours: int = 24,
        enabled: bool = True
    ):
        """
        Initialize the file cache.

        Args:
            cache_dir: Directory to store cache files
            ttl_hours: Time-to-live for cached items in hours
            enabled: Whether caching is enabled
        """
        self.cache_dir = Path(cache_dir)
        self.ttl = timedelta(hours=ttl_hours)
        self.enabled = enabled
        self.logger = get_logger("cache")

        if self.enabled:
            self.cache_dir.mkdir(parents=True, exist_ok=True)

    def _hash_key(self, key: str) -> str:
        """Generate SHA256 hash of the key for filename."""
        return hashlib.sha256(key.encode("utf-8")).hexdigest()

    def _get_path(self, key: str) -> Path:
        """
        Get cache file path using first 2 chars as subdirectory.
        This prevents too many files in a single directory.
        """
        hash_key = self._hash_key(key)
        subdir = self.cache_dir / hash_key[:2]
        subdir.mkdir(exist_ok=True)
        return subdir / f"{hash_key}.json"

    def _is_expired(self, path: Path) -> bool:
        """Check if cached file has expired based on TTL."""
        if not path.exists():
            return True
        mtime = datetime.fromtimestamp(path.stat().st_mtime)
        return datetime.now() - mtime > self.ttl

    def get(self, key: str) -> Optional[str]:
        """
        Retrieve cached content if valid.

        Args:
            key: Cache key (typically URL)

        Returns:
            Cached content string or None if not found/expired
        """
        if not self.enabled:
            return None

        path = self._get_path(key)

        if not path.exists():
            return None

        if self._is_expired(path):
            self.logger.debug(f"Cache expired: {key[:50]}...")
            return None

        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
                self.logger.debug(f"Cache hit: {key[:50]}...")
                return data.get("content")
        except (json.JSONDecodeError, IOError) as e:
            self.logger.warning(f"Cache read error: {e}")
            return None

    def set(self, key: str, value: str) -> None:
        """
        Store content in cache with metadata.

        Args:
            key: Cache key (typically URL)
            value: Content to cache
        """
        if not self.enabled:
            return

        path = self._get_path(key)
        data = {
            "key": key,
            "content": value,
            "cached_at": datetime.now().isoformat()
        }

        try:
            with open(path, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False)
            self.logger.debug(f"Cached: {key[:50]}...")
        except IOError as e:
            self.logger.error(f"Cache write error: {e}")

    def exists(self, key: str) -> bool:
        """Check if a valid (non-expired) cache entry exists."""
        if not self.enabled:
            return False
        path = self._get_path(key)
        return path.exists() and not self._is_expired(path)

    def delete(self, key: str) -> bool:
        """
        Delete a cached item.

        Returns:
            True if item was deleted, False if not found
        """
        path = self._get_path(key)
        if path.exists():
            path.unlink()
            return True
        return False

    def clear(self) -> int:
        """
        Remove all cached files.

        Returns:
            Count of files removed
        """
        count = 0
        if self.cache_dir.exists():
            for subdir in self.cache_dir.iterdir():
                if subdir.is_dir():
                    for file in subdir.iterdir():
                        if file.suffix == ".json":
                            file.unlink()
                            count += 1
                    # Remove empty subdirectory
                    try:
                        subdir.rmdir()
                    except OSError:
                        pass
        self.logger.info(f"Cleared {count} cached files")
        return count

    def clear_expired(self) -> int:
        """
        Remove only expired cache files.

        Returns:
            Count of expired files removed
        """
        count = 0
        if self.cache_dir.exists():
            for subdir in self.cache_dir.iterdir():
                if subdir.is_dir():
                    for file in subdir.iterdir():
                        if file.suffix == ".json" and self._is_expired(file):
                            file.unlink()
                            count += 1
        self.logger.info(f"Cleared {count} expired cache files")
        return count

    def stats(self) -> dict:
        """Get cache statistics."""
        total = 0
        expired = 0
        size_bytes = 0

        if self.cache_dir.exists():
            for subdir in self.cache_dir.iterdir():
                if subdir.is_dir():
                    for file in subdir.iterdir():
                        if file.suffix == ".json":
                            total += 1
                            size_bytes += file.stat().st_size
                            if self._is_expired(file):
                                expired += 1

        return {
            "total_entries": total,
            "expired_entries": expired,
            "valid_entries": total - expired,
            "size_mb": round(size_bytes / (1024 * 1024), 2)
        }
