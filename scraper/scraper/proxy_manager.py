"""
Proxy Manager for rotating proxies to avoid IP blocking.
Supports multiple proxy formats and automatic rotation with health checking.
"""

import asyncio
import random
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Set
from pathlib import Path

from core.logger import get_logger


@dataclass
class ProxyStats:
    """Statistics for a single proxy."""
    total_requests: int = 0
    successful_requests: int = 0
    failed_requests: int = 0
    last_used: float = 0.0
    last_success: float = 0.0
    last_failure: float = 0.0
    avg_response_time: float = 0.0
    consecutive_failures: int = 0
    is_blocked: bool = False
    blocked_until: float = 0.0


class ProxyManager:
    """
    Manages proxy rotation with health tracking and automatic failover.

    Features:
    - Round-robin and random rotation strategies
    - Automatic health checking and blocking of bad proxies
    - Support for authenticated proxies
    - Configurable cooldown periods
    - Statistics tracking per proxy
    """

    # Proxy blocking thresholds
    MAX_CONSECUTIVE_FAILURES = 3
    BLOCK_DURATION_SECONDS = 300  # 5 minutes
    MIN_SUCCESS_RATE = 0.3  # 30%

    def __init__(
        self,
        proxy_list: Optional[List[str]] = None,
        proxy_file: Optional[str] = None,
        rotation_strategy: str = "round_robin",  # or "random", "least_used"
        enabled: bool = True
    ):
        """
        Initialize proxy manager.

        Args:
            proxy_list: List of proxy URLs (e.g., ["http://user:pass@host:port"])
            proxy_file: Path to file containing proxy URLs (one per line)
            rotation_strategy: How to select next proxy
            enabled: Whether proxy rotation is enabled
        """
        self.logger = get_logger("proxy_manager")
        self.enabled = enabled
        self.rotation_strategy = rotation_strategy

        self.proxies: List[str] = []
        self.proxy_stats: Dict[str, ProxyStats] = {}
        self.current_index = 0
        self._lock = asyncio.Lock()

        # Load proxies
        if proxy_list:
            self._add_proxies(proxy_list)

        if proxy_file:
            self._load_from_file(proxy_file)

        if self.enabled and not self.proxies:
            self.logger.warning("Proxy manager enabled but no proxies configured")
            self.enabled = False

    def _add_proxies(self, proxy_list: List[str]) -> None:
        """Add proxies to the pool."""
        for proxy in proxy_list:
            proxy = proxy.strip()
            if proxy and proxy not in self.proxies:
                # Normalize proxy URL
                if not proxy.startswith(('http://', 'https://', 'socks4://', 'socks5://')):
                    proxy = f"http://{proxy}"

                self.proxies.append(proxy)
                self.proxy_stats[proxy] = ProxyStats()
                self.logger.debug(f"Added proxy: {self._mask_proxy(proxy)}")

        self.logger.info(f"Loaded {len(self.proxies)} proxies")

    def _load_from_file(self, file_path: str) -> None:
        """Load proxies from a file."""
        path = Path(file_path)
        if not path.exists():
            self.logger.warning(f"Proxy file not found: {file_path}")
            return

        try:
            with open(path, 'r') as f:
                lines = f.readlines()

            proxies = [line.strip() for line in lines if line.strip() and not line.startswith('#')]
            self._add_proxies(proxies)

        except Exception as e:
            self.logger.error(f"Failed to load proxy file: {e}")

    def _mask_proxy(self, proxy: str) -> str:
        """Mask proxy credentials for logging."""
        if '@' in proxy:
            # Has credentials - mask them
            parts = proxy.split('@')
            return f"***@{parts[-1]}"
        return proxy

    async def get_next_proxy(self) -> Optional[str]:
        """
        Get the next available proxy based on rotation strategy.

        Returns:
            Proxy URL or None if no proxies available/enabled
        """
        if not self.enabled or not self.proxies:
            return None

        async with self._lock:
            available = self._get_available_proxies()

            if not available:
                self.logger.warning("No available proxies - all blocked or failed")
                # Try to unblock proxies that have waited long enough
                self._check_unblock_proxies()
                available = self._get_available_proxies()

                if not available:
                    return None

            if self.rotation_strategy == "random":
                proxy = random.choice(available)
            elif self.rotation_strategy == "least_used":
                proxy = min(available, key=lambda p: self.proxy_stats[p].total_requests)
            else:  # round_robin
                # Find next available proxy in order
                for _ in range(len(self.proxies)):
                    proxy = self.proxies[self.current_index]
                    self.current_index = (self.current_index + 1) % len(self.proxies)
                    if proxy in available:
                        break

            # Update stats
            stats = self.proxy_stats[proxy]
            stats.total_requests += 1
            stats.last_used = time.time()

            self.logger.debug(f"Selected proxy: {self._mask_proxy(proxy)}")
            return proxy

    def _get_available_proxies(self) -> List[str]:
        """Get list of non-blocked proxies."""
        now = time.time()
        available = []

        for proxy in self.proxies:
            stats = self.proxy_stats[proxy]

            # Check if blocked
            if stats.is_blocked:
                if now >= stats.blocked_until:
                    # Unblock
                    stats.is_blocked = False
                    stats.consecutive_failures = 0
                    self.logger.info(f"Proxy unblocked: {self._mask_proxy(proxy)}")
                else:
                    continue

            available.append(proxy)

        return available

    def _check_unblock_proxies(self) -> None:
        """Check and unblock proxies whose block time has expired."""
        now = time.time()

        for proxy, stats in self.proxy_stats.items():
            if stats.is_blocked and now >= stats.blocked_until:
                stats.is_blocked = False
                stats.consecutive_failures = 0
                self.logger.info(f"Proxy unblocked: {self._mask_proxy(proxy)}")

    async def report_success(self, proxy: str, response_time: float = 0.0) -> None:
        """
        Report successful request for a proxy.

        Args:
            proxy: The proxy URL
            response_time: Request response time in seconds
        """
        if proxy not in self.proxy_stats:
            return

        async with self._lock:
            stats = self.proxy_stats[proxy]
            stats.successful_requests += 1
            stats.last_success = time.time()
            stats.consecutive_failures = 0

            # Update average response time
            if response_time > 0:
                if stats.avg_response_time == 0:
                    stats.avg_response_time = response_time
                else:
                    # Exponential moving average
                    stats.avg_response_time = 0.9 * stats.avg_response_time + 0.1 * response_time

    async def report_failure(self, proxy: str, block: bool = False) -> None:
        """
        Report failed request for a proxy.

        Args:
            proxy: The proxy URL
            block: Force block the proxy immediately
        """
        if proxy not in self.proxy_stats:
            return

        async with self._lock:
            stats = self.proxy_stats[proxy]
            stats.failed_requests += 1
            stats.last_failure = time.time()
            stats.consecutive_failures += 1

            # Check if should block
            should_block = block or stats.consecutive_failures >= self.MAX_CONSECUTIVE_FAILURES

            # Also check success rate if we have enough data
            if stats.total_requests >= 10:
                success_rate = stats.successful_requests / stats.total_requests
                if success_rate < self.MIN_SUCCESS_RATE:
                    should_block = True

            if should_block and not stats.is_blocked:
                stats.is_blocked = True
                stats.blocked_until = time.time() + self.BLOCK_DURATION_SECONDS
                self.logger.warning(
                    f"Proxy blocked for {self.BLOCK_DURATION_SECONDS}s: "
                    f"{self._mask_proxy(proxy)} "
                    f"(failures: {stats.consecutive_failures})"
                )

    def get_proxy_for_playwright(self, proxy: Optional[str] = None) -> Optional[Dict]:
        """
        Get proxy configuration for Playwright.

        Args:
            proxy: Specific proxy URL or None to use internal rotation

        Returns:
            Dict with 'server' and optionally 'username'/'password' keys
        """
        if not proxy:
            return None

        # Parse proxy URL
        # Format: http://user:pass@host:port or http://host:port
        result = {'server': proxy}

        if '@' in proxy:
            # Has credentials
            proto_rest = proxy.split('://')
            if len(proto_rest) == 2:
                proto = proto_rest[0]
                rest = proto_rest[1]

                creds_host = rest.split('@')
                if len(creds_host) == 2:
                    creds = creds_host[0]
                    host = creds_host[1]

                    user_pass = creds.split(':')
                    if len(user_pass) == 2:
                        result = {
                            'server': f"{proto}://{host}",
                            'username': user_pass[0],
                            'password': user_pass[1]
                        }

        return result

    def get_proxy_for_selenium(self, proxy: Optional[str] = None) -> Optional[str]:
        """
        Get proxy configuration for Selenium.

        Args:
            proxy: Specific proxy URL or None

        Returns:
            Proxy URL string for Selenium
        """
        return proxy

    def stats(self) -> Dict:
        """Get proxy manager statistics."""
        if not self.enabled:
            return {"enabled": False}

        total_requests = sum(s.total_requests for s in self.proxy_stats.values())
        total_success = sum(s.successful_requests for s in self.proxy_stats.values())
        total_failed = sum(s.failed_requests for s in self.proxy_stats.values())
        blocked_count = sum(1 for s in self.proxy_stats.values() if s.is_blocked)

        return {
            "enabled": True,
            "total_proxies": len(self.proxies),
            "available_proxies": len(self._get_available_proxies()),
            "blocked_proxies": blocked_count,
            "total_requests": total_requests,
            "successful_requests": total_success,
            "failed_requests": total_failed,
            "success_rate": (total_success / total_requests * 100) if total_requests > 0 else 0,
            "rotation_strategy": self.rotation_strategy
        }

    def get_detailed_stats(self) -> List[Dict]:
        """Get detailed statistics for each proxy."""
        result = []

        for proxy in self.proxies:
            stats = self.proxy_stats[proxy]
            success_rate = (
                stats.successful_requests / stats.total_requests * 100
                if stats.total_requests > 0 else 0
            )

            result.append({
                "proxy": self._mask_proxy(proxy),
                "total_requests": stats.total_requests,
                "successful": stats.successful_requests,
                "failed": stats.failed_requests,
                "success_rate": round(success_rate, 1),
                "avg_response_time": round(stats.avg_response_time, 3),
                "consecutive_failures": stats.consecutive_failures,
                "is_blocked": stats.is_blocked
            })

        return result

    def reset_stats(self) -> None:
        """Reset all proxy statistics."""
        for proxy in self.proxies:
            self.proxy_stats[proxy] = ProxyStats()
        self.current_index = 0
        self.logger.info("Proxy stats reset")

    def add_proxy(self, proxy: str) -> bool:
        """
        Add a new proxy at runtime.

        Args:
            proxy: Proxy URL to add

        Returns:
            True if added, False if already exists
        """
        proxy = proxy.strip()
        if not proxy.startswith(('http://', 'https://', 'socks4://', 'socks5://')):
            proxy = f"http://{proxy}"

        if proxy in self.proxies:
            return False

        self.proxies.append(proxy)
        self.proxy_stats[proxy] = ProxyStats()
        self.logger.info(f"Added proxy: {self._mask_proxy(proxy)}")

        if not self.enabled:
            self.enabled = True
            self.logger.info("Proxy manager enabled")

        return True

    def remove_proxy(self, proxy: str) -> bool:
        """
        Remove a proxy at runtime.

        Args:
            proxy: Proxy URL to remove

        Returns:
            True if removed, False if not found
        """
        if proxy not in self.proxies:
            return False

        self.proxies.remove(proxy)
        del self.proxy_stats[proxy]

        # Adjust current index if needed
        if self.current_index >= len(self.proxies):
            self.current_index = 0

        self.logger.info(f"Removed proxy: {self._mask_proxy(proxy)}")

        if not self.proxies:
            self.enabled = False
            self.logger.warning("No proxies remaining - proxy manager disabled")

        return True
