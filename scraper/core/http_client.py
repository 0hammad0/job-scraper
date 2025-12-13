"""
Async HTTP client with retry logic, rate limiting, and caching.
Built on aiohttp for efficient concurrent requests.
"""

import asyncio
from typing import Any, Dict, Optional
from urllib.parse import urlencode

import aiohttp

from .cache import FileCache
from .logger import get_logger
from .rate_limiter import RateLimiter


class HTTPClient:
    """
    Async HTTP client with built-in retry, rate limiting, and caching.

    Features:
    - Exponential backoff retry on failures
    - Integration with RateLimiter
    - File-based response caching
    - Realistic browser headers
    """

    def __init__(
        self,
        user_agent: str,
        timeout: int = 30,
        max_retries: int = 3,
        retry_delay: float = 1.0,
        rate_limiter: Optional[RateLimiter] = None,
        cache: Optional[FileCache] = None
    ):
        """
        Initialize HTTP client.

        Args:
            user_agent: User-Agent header string
            timeout: Request timeout in seconds
            max_retries: Maximum retry attempts
            retry_delay: Base delay between retries
            rate_limiter: Optional rate limiter instance
            cache: Optional file cache instance
        """
        self.user_agent = user_agent
        self.timeout = aiohttp.ClientTimeout(total=timeout)
        self.max_retries = max_retries
        self.retry_delay = retry_delay
        self.rate_limiter = rate_limiter
        self.cache = cache
        self.session: Optional[aiohttp.ClientSession] = None
        self.logger = get_logger("http")

        # Statistics
        self.total_requests = 0
        self.successful_requests = 0
        self.failed_requests = 0
        self.cache_hits = 0

    async def __aenter__(self) -> "HTTPClient":
        """Create aiohttp session on context entry."""
        headers = {
            "User-Agent": self.user_agent,
            "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,image/webp,*/*;q=0.8",
            "Accept-Language": "en-US,en;q=0.5",
            "Accept-Encoding": "gzip, deflate, br",
            "Connection": "keep-alive",
            "Upgrade-Insecure-Requests": "1",
            "Sec-Fetch-Dest": "document",
            "Sec-Fetch-Mode": "navigate",
            "Sec-Fetch-Site": "none",
            "Sec-Fetch-User": "?1",
            "Cache-Control": "max-age=0"
        }

        connector = aiohttp.TCPConnector(
            limit=100,
            limit_per_host=10,
            ttl_dns_cache=300
        )

        self.session = aiohttp.ClientSession(
            timeout=self.timeout,
            headers=headers,
            connector=connector
        )
        return self

    async def __aexit__(self, *args) -> None:
        """Close session on context exit."""
        if self.session:
            await self.session.close()

    async def get(
        self,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        use_cache: bool = True,
        headers: Optional[Dict[str, str]] = None
    ) -> Optional[str]:
        """
        Perform GET request with caching and rate limiting.

        Args:
            url: Target URL
            params: Query parameters
            use_cache: Whether to use caching
            headers: Additional headers

        Returns:
            Response body as string or None on failure
        """
        # Build full URL with params
        full_url = url
        if params:
            query = urlencode(params)
            full_url = f"{url}?{query}"

        # Check cache first
        if use_cache and self.cache:
            cached = self.cache.get(full_url)
            if cached:
                self.cache_hits += 1
                self.logger.debug(f"Cache hit: {url[:60]}...")
                return cached

        # Apply rate limiting
        if self.rate_limiter:
            wait_time = await self.rate_limiter.acquire()
            if wait_time > 0:
                self.logger.debug(f"Rate limited, waited {wait_time:.2f}s")

        # Fetch with retry
        self.total_requests += 1
        content = await self._fetch_with_retry(full_url, headers)

        # Cache successful response
        if content and use_cache and self.cache:
            self.cache.set(full_url, content)

        return content

    async def _fetch_with_retry(
        self,
        url: str,
        headers: Optional[Dict[str, str]] = None
    ) -> Optional[str]:
        """
        Fetch URL with exponential backoff retry.

        Args:
            url: Target URL
            headers: Additional headers

        Returns:
            Response body or None on failure
        """
        if not self.session:
            raise RuntimeError("HTTPClient must be used as async context manager")

        for attempt in range(self.max_retries):
            try:
                async with self.session.get(url, headers=headers) as response:
                    if response.status == 200:
                        self.successful_requests += 1
                        content = await response.text()
                        self.logger.debug(f"Fetched: {url[:60]}... ({len(content)} bytes)")
                        return content

                    elif response.status == 429:
                        # Rate limited by server
                        wait = (2 ** attempt) * self.retry_delay * 2
                        self.logger.warning(f"Rate limited (429), waiting {wait:.1f}s...")
                        await asyncio.sleep(wait)

                    elif response.status >= 500:
                        # Server error - retry
                        wait = (2 ** attempt) * self.retry_delay
                        self.logger.warning(
                            f"Server error {response.status}, retry in {wait:.1f}s..."
                        )
                        await asyncio.sleep(wait)

                    elif response.status == 404:
                        # Not found - don't retry
                        self.logger.warning(f"Not found (404): {url[:60]}...")
                        self.failed_requests += 1
                        return None

                    else:
                        # Other client error - don't retry
                        self.logger.error(f"HTTP {response.status}: {url[:60]}...")
                        self.failed_requests += 1
                        return None

            except aiohttp.ClientError as e:
                wait = (2 ** attempt) * self.retry_delay
                self.logger.warning(f"Client error: {e}, retry in {wait:.1f}s...")
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(wait)

            except asyncio.TimeoutError:
                wait = (2 ** attempt) * self.retry_delay
                self.logger.warning(f"Timeout, retry in {wait:.1f}s...")
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(wait)

        self.failed_requests += 1
        self.logger.error(f"Failed after {self.max_retries} retries: {url[:60]}...")
        return None

    async def post(
        self,
        url: str,
        data: Optional[Dict[str, Any]] = None,
        json_data: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        use_cache: bool = False
    ) -> Optional[str]:
        """
        Perform POST request with retry logic.

        Args:
            url: Target URL
            data: Form data
            json_data: JSON body
            headers: Additional headers
            use_cache: Whether to use caching for POST

        Returns:
            Response body or None on failure
        """
        if not self.session:
            raise RuntimeError("HTTPClient must be used as async context manager")

        # Generate cache key from URL + body
        if use_cache and self.cache and json_data:
            import json as json_module
            cache_key = f"POST:{url}:{json_module.dumps(json_data, sort_keys=True)}"
            cached = self.cache.get(cache_key)
            if cached:
                self.cache_hits += 1
                return cached

        if self.rate_limiter:
            await self.rate_limiter.acquire()

        self.total_requests += 1

        for attempt in range(self.max_retries):
            try:
                async with self.session.post(
                    url, data=data, json=json_data, headers=headers
                ) as response:
                    if response.status == 200:
                        self.successful_requests += 1
                        content = await response.text()

                        # Cache if enabled
                        if use_cache and self.cache and json_data:
                            import json as json_module
                            cache_key = f"POST:{url}:{json_module.dumps(json_data, sort_keys=True)}"
                            self.cache.set(cache_key, content)

                        return content

                    elif response.status == 429:
                        wait = (2 ** attempt) * self.retry_delay * 2
                        self.logger.warning(f"Rate limited (429), waiting {wait:.1f}s...")
                        await asyncio.sleep(wait)

                    elif response.status >= 500:
                        wait = (2 ** attempt) * self.retry_delay
                        self.logger.warning(f"Server error {response.status}, retry {attempt+1}...")
                        await asyncio.sleep(wait)

                    else:
                        self.failed_requests += 1
                        self.logger.error(f"POST failed {response.status}: {url[:60]}...")
                        return None

            except aiohttp.ClientError as e:
                wait = (2 ** attempt) * self.retry_delay
                self.logger.warning(f"POST client error: {e}, retry in {wait:.1f}s...")
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(wait)
            except asyncio.TimeoutError:
                wait = (2 ** attempt) * self.retry_delay
                self.logger.warning(f"POST timeout, retry in {wait:.1f}s...")
                if attempt < self.max_retries - 1:
                    await asyncio.sleep(wait)

        self.failed_requests += 1
        self.logger.error(f"POST failed after {self.max_retries} retries: {url[:60]}...")
        return None

    async def get_json(
        self,
        url: str,
        params: Optional[Dict[str, Any]] = None,
        use_cache: bool = True,
        headers: Optional[Dict[str, str]] = None
    ) -> Optional[Dict[str, Any]]:
        """
        Perform GET request and return JSON.

        Args:
            url: Target URL
            params: Query parameters
            use_cache: Whether to use caching
            headers: Additional headers

        Returns:
            Parsed JSON dict or None on failure
        """
        import json as json_module
        content = await self.get(url, params, use_cache, headers)
        if content:
            try:
                return json_module.loads(content)
            except json_module.JSONDecodeError as e:
                self.logger.error(f"JSON decode error: {e}")
        return None

    async def post_json(
        self,
        url: str,
        json_data: Optional[Dict[str, Any]] = None,
        headers: Optional[Dict[str, str]] = None,
        use_cache: bool = False
    ) -> Optional[Dict[str, Any]]:
        """
        Perform POST request and return JSON.

        Args:
            url: Target URL
            json_data: JSON body
            headers: Additional headers
            use_cache: Whether to use caching

        Returns:
            Parsed JSON dict or None on failure
        """
        import json as json_module
        content = await self.post(url, json_data=json_data, headers=headers, use_cache=use_cache)
        if content:
            try:
                return json_module.loads(content)
            except json_module.JSONDecodeError as e:
                self.logger.error(f"JSON decode error: {e}")
        return None

    def stats(self) -> dict:
        """Get HTTP client statistics."""
        return {
            "total_requests": self.total_requests,
            "successful_requests": self.successful_requests,
            "failed_requests": self.failed_requests,
            "cache_hits": self.cache_hits,
            "success_rate": round(
                self.successful_requests / self.total_requests * 100
                if self.total_requests > 0 else 0, 1
            )
        }
