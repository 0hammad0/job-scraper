"""
Source Registry for job sources.
Manages registration and retrieval of job source implementations.
"""

from typing import Dict, List, Optional, Type

from .base import JobSource, SourceConfig, SourceType, FilterConfig


class SourceRegistry:
    """
    Registry for job source implementations.

    Provides a central place to register and retrieve job sources
    by their name/type.
    """

    _sources: Dict[str, Type[JobSource]] = {}
    _instances: Dict[str, JobSource] = {}

    @classmethod
    def register(cls, source_class: Type[JobSource]) -> Type[JobSource]:
        """
        Register a job source class.

        Can be used as a decorator:
            @SourceRegistry.register
            class MySource(JobSource):
                ...

        Args:
            source_class: The JobSource subclass to register

        Returns:
            The registered class (for decorator usage)
        """
        name = source_class.name
        if not name:
            name = source_class.__name__.lower().replace("source", "")
        cls._sources[name] = source_class
        return source_class

    @classmethod
    def get(cls, name: str) -> Optional[Type[JobSource]]:
        """
        Get a job source class by name.

        Args:
            name: The source name (e.g., "dice", "linkedin")

        Returns:
            The JobSource subclass, or None if not found
        """
        return cls._sources.get(name.lower())

    @classmethod
    def get_instance(
        cls,
        name: str,
        headless: bool = True,
        proxy_config: Optional[Dict] = None,
        broadcast_callback: Optional[callable] = None,
        **kwargs
    ) -> Optional[JobSource]:
        """
        Get or create a job source instance.

        Args:
            name: The source name
            headless: Run browser in headless mode
            proxy_config: Proxy configuration
            broadcast_callback: Callback for broadcasting events
            **kwargs: Additional arguments for source initialization

        Returns:
            A JobSource instance, or None if source not found
        """
        source_class = cls.get(name)
        if not source_class:
            return None

        # Create a unique key for this configuration
        instance_key = f"{name}_{headless}_{id(proxy_config)}"

        # Check if we already have an instance with this config
        if instance_key in cls._instances:
            instance = cls._instances[instance_key]
            # Update broadcast callback if provided
            if broadcast_callback:
                instance.broadcast_callback = broadcast_callback
            return instance

        # Create new instance
        instance = source_class(
            headless=headless,
            proxy_config=proxy_config,
            broadcast_callback=broadcast_callback,
            **kwargs
        )
        cls._instances[instance_key] = instance
        return instance

    @classmethod
    def list_sources(cls) -> List[str]:
        """Get list of registered source names."""
        return list(cls._sources.keys())

    @classmethod
    def list_configs(cls) -> List[SourceConfig]:
        """Get list of all source configurations."""
        configs = []
        for source_class in cls._sources.values():
            try:
                configs.append(source_class.get_config())
            except NotImplementedError:
                pass
        return configs

    @classmethod
    def get_config(cls, name: str) -> Optional[SourceConfig]:
        """Get configuration for a specific source."""
        source_class = cls.get(name)
        if source_class:
            try:
                return source_class.get_config()
            except NotImplementedError:
                pass
        return None

    @classmethod
    async def cleanup_all(cls) -> None:
        """Clean up all source instances."""
        for instance in cls._instances.values():
            try:
                if instance._initialized:
                    await instance.cleanup()
            except Exception:
                pass
        cls._instances.clear()

    @classmethod
    def clear(cls) -> None:
        """Clear all registered sources and instances."""
        cls._sources.clear()
        cls._instances.clear()


# Export commonly used items
__all__ = [
    "JobSource",
    "SourceConfig",
    "SourceType",
    "FilterConfig",
    "SourceRegistry",
]
