"""
Logging module with rotating file handler and WebSocket broadcast capability.
Provides both console and file logging with daily rotation.
"""

import logging
import sys
from datetime import datetime
from logging.handlers import TimedRotatingFileHandler
from pathlib import Path
from typing import Callable, List, Optional
import asyncio


class WebSocketLogHandler(logging.Handler):
    """Custom log handler that broadcasts logs via WebSocket."""

    def __init__(self):
        super().__init__()
        self._callbacks: List[Callable] = []
        self._loop: Optional[asyncio.AbstractEventLoop] = None

    def add_callback(self, callback: Callable) -> None:
        """Add a callback function to receive log messages."""
        self._callbacks.append(callback)

    def remove_callback(self, callback: Callable) -> None:
        """Remove a callback function."""
        if callback in self._callbacks:
            self._callbacks.remove(callback)

    def emit(self, record: logging.LogRecord) -> None:
        """Emit a log record to all registered callbacks."""
        if not self._callbacks:
            return

        log_entry = {
            "timestamp": datetime.fromtimestamp(record.created).strftime("%H:%M:%S"),
            "level": record.levelname,
            "module": record.name.split(".")[-1][:10],
            "message": record.getMessage()
        }

        for callback in self._callbacks:
            try:
                if asyncio.iscoroutinefunction(callback):
                    try:
                        loop = asyncio.get_running_loop()
                        loop.create_task(callback(log_entry))
                    except RuntimeError:
                        pass
                else:
                    callback(log_entry)
            except Exception:
                pass


# Global WebSocket handler for broadcasting logs
ws_handler = WebSocketLogHandler()
ws_handler.setLevel(logging.DEBUG)


def setup_logger(
    name: str = "dice_scraper",
    log_level: str = "INFO",
    log_dir: Path = Path("./logs"),
    retention_days: int = 7
) -> logging.Logger:
    """
    Configure and return a logger with console and rotating file handlers.

    Args:
        name: Logger name
        log_level: Logging level for console (DEBUG, INFO, WARNING, ERROR)
        log_dir: Directory for log files
        retention_days: Number of days to keep log files

    Returns:
        Configured logger instance
    """
    log_dir = Path(log_dir)
    log_dir.mkdir(parents=True, exist_ok=True)

    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)
    logger.handlers.clear()

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)-15s | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S"
    )

    # Console handler
    console_handler = logging.StreamHandler(sys.stdout)
    console_handler.setLevel(getattr(logging, log_level.upper(), logging.INFO))
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)

    # File handler with daily rotation
    log_file = log_dir / "dice_scraper.log"
    file_handler = TimedRotatingFileHandler(
        filename=str(log_file),
        when="midnight",
        interval=1,
        backupCount=retention_days,
        encoding="utf-8"
    )
    file_handler.setLevel(logging.DEBUG)
    file_handler.setFormatter(formatter)
    file_handler.suffix = "%Y-%m-%d"
    logger.addHandler(file_handler)

    # WebSocket handler for UI broadcast
    ws_handler.setFormatter(formatter)
    logger.addHandler(ws_handler)

    return logger


def get_logger(name: str = "dice_scraper") -> logging.Logger:
    """Get an existing logger or create a new one."""
    return logging.getLogger(name)


def add_log_callback(callback: Callable) -> None:
    """Add a callback to receive log messages for WebSocket broadcast."""
    ws_handler.add_callback(callback)


def remove_log_callback(callback: Callable) -> None:
    """Remove a log callback."""
    ws_handler.remove_callback(callback)


# Alias for consistency
setup_logging = setup_logger
