"""
Token bucket rate limiter for async operations.
Prevents overwhelming the target server with requests.
"""

import asyncio
import time
from typing import Optional


class RateLimiter:
    """
    Token bucket rate limiter for controlling request rate.

    The token bucket algorithm allows for burst traffic while
    maintaining an average rate limit over time.
    """

    def __init__(
        self,
        requests_per_period: int = 10,
        period_seconds: float = 1.0,
        enabled: bool = True
    ):
        """
        Initialize the rate limiter.

        Args:
            requests_per_period: Maximum requests allowed per period
            period_seconds: Time period in seconds
            enabled: Whether rate limiting is active
        """
        self.capacity = requests_per_period
        self.tokens = float(requests_per_period)
        self.refill_rate = requests_per_period / period_seconds
        self.last_refill = time.monotonic()
        self.enabled = enabled
        self._lock = asyncio.Lock()

        # Statistics
        self.total_requests = 0
        self.total_waits = 0
        self.total_wait_time = 0.0

    def _refill(self) -> None:
        """Add tokens based on elapsed time since last refill."""
        now = time.monotonic()
        elapsed = now - self.last_refill
        self.tokens = min(
            self.capacity,
            self.tokens + elapsed * self.refill_rate
        )
        self.last_refill = now

    async def acquire(self) -> float:
        """
        Wait for and consume a token.

        Returns:
            Time waited in seconds (0 if no wait was needed)
        """
        if not self.enabled:
            return 0.0

        wait_time = 0.0

        async with self._lock:
            self._refill()
            self.total_requests += 1

            while self.tokens < 1:
                # Calculate time needed for 1 token
                needed = (1 - self.tokens) / self.refill_rate
                wait_time += needed
                self.total_waits += 1
                self.total_wait_time += needed

                await asyncio.sleep(needed)
                self._refill()

            self.tokens -= 1

        return wait_time

    def available_tokens(self) -> float:
        """Get current number of available tokens."""
        self._refill()
        return self.tokens

    def reset(self) -> None:
        """Reset the rate limiter to full capacity."""
        self.tokens = float(self.capacity)
        self.last_refill = time.monotonic()

    def stats(self) -> dict:
        """Get rate limiter statistics."""
        return {
            "enabled": self.enabled,
            "capacity": self.capacity,
            "available_tokens": round(self.available_tokens(), 2),
            "total_requests": self.total_requests,
            "total_waits": self.total_waits,
            "total_wait_time_seconds": round(self.total_wait_time, 2),
            "avg_wait_time": round(
                self.total_wait_time / self.total_waits
                if self.total_waits > 0 else 0, 3
            )
        }


class AdaptiveRateLimiter(RateLimiter):
    """
    Rate limiter that adapts based on server responses.
    Slows down when receiving 429 errors, speeds up on success.
    """

    def __init__(
        self,
        requests_per_period: int = 10,
        period_seconds: float = 1.0,
        min_rate: float = 0.5,
        max_rate: float = 20.0,
        enabled: bool = True
    ):
        super().__init__(requests_per_period, period_seconds, enabled)
        self.min_rate = min_rate
        self.max_rate = max_rate
        self.consecutive_success = 0
        self.consecutive_errors = 0

    def on_success(self) -> None:
        """Called when a request succeeds."""
        self.consecutive_success += 1
        self.consecutive_errors = 0

        # Speed up after 10 consecutive successes
        if self.consecutive_success >= 10:
            new_capacity = min(self.max_rate, self.capacity * 1.1)
            if new_capacity != self.capacity:
                self.capacity = new_capacity
                self.refill_rate = self.capacity
            self.consecutive_success = 0

    def on_rate_limited(self) -> None:
        """Called when receiving a 429 response."""
        self.consecutive_errors += 1
        self.consecutive_success = 0

        # Slow down immediately
        self.capacity = max(self.min_rate, self.capacity * 0.5)
        self.refill_rate = self.capacity
        self.tokens = 0  # Force wait before next request
