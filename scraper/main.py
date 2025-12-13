"""
CLI entry point for Dice.com job scraper.
Provides command-line interface for scraping jobs using browser automation.
"""

import asyncio
import argparse
import sys

from config.settings import get_settings
from core.logger import setup_logging, get_logger
from db.mongo import MongoDB
from scraper.orchestrator import Orchestrator
from scraper.proxy_manager import ProxyManager


def parse_args():
    """Parse command line arguments."""
    parser = argparse.ArgumentParser(
        description="Dice.com Job Scraper - Search and scrape job listings using browser automation",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  python main.py "python developer" --limit 20
  python main.py "react engineer" --limit 50 --no-details
  python main.py "devops" --headful
  python main.py "data scientist" --limit 10 --selenium

The scraper uses browser automation (Playwright/Selenium) to handle JavaScript-rendered content.
        """
    )

    parser.add_argument(
        "query",
        type=str,
        help="Job search query (e.g., 'python developer', 'react engineer')"
    )

    parser.add_argument(
        "-l", "--limit",
        type=int,
        default=20,
        help="Maximum number of jobs to scrape (default: 20)"
    )

    parser.add_argument(
        "--no-details",
        action="store_true",
        help="Skip fetching full job details (faster, less data)"
    )

    parser.add_argument(
        "--headful",
        action="store_true",
        help="Run browser in headful (visible) mode for debugging"
    )

    parser.add_argument(
        "--selenium",
        action="store_true",
        help="Force use Selenium instead of Playwright"
    )

    parser.add_argument(
        "--concurrent",
        type=int,
        default=None,
        help="Number of concurrent workers (default: from settings)"
    )

    parser.add_argument(
        "-v", "--verbose",
        action="store_true",
        help="Enable verbose (DEBUG) logging"
    )

    parser.add_argument(
        "--proxy",
        type=str,
        default=None,
        help="Proxy URL (e.g., http://user:pass@host:port)"
    )

    parser.add_argument(
        "--proxy-file",
        type=str,
        default=None,
        help="Path to file containing proxy URLs (one per line)"
    )

    return parser.parse_args()


async def main():
    """Main entry point."""
    args = parse_args()

    # Get settings
    settings = get_settings()

    # Ensure directories exist
    settings.ensure_directories()

    # Setup logging
    log_level = "DEBUG" if args.verbose else settings.log_level
    setup_logging(
        name="dice_scraper",
        log_level=log_level,
        log_dir=settings.log_dir,
        retention_days=settings.log_retention_days
    )

    logger = get_logger("cli")

    print("\n" + "=" * 60)
    print("Dice.com Job Scraper v2.0 (Browser Automation)")
    print("=" * 60)
    print(f"Query: {args.query}")
    print(f"Limit: {args.limit}")
    print(f"Fetch details: {not args.no_details}")
    print(f"Browser mode: {'Headful' if args.headful else 'Headless'}")
    print(f"Browser engine: {'Selenium' if args.selenium else 'Playwright (with Selenium fallback)'}")
    print("=" * 60 + "\n")

    logger.info(f"Starting scrape: query='{args.query}', limit={args.limit}")

    # Override concurrent requests if specified
    if args.concurrent:
        settings.concurrent_requests = args.concurrent

    # Initialize proxy manager
    proxy_manager = None
    if args.proxy or args.proxy_file:
        proxy_list = [args.proxy] if args.proxy else None
        proxy_manager = ProxyManager(
            proxy_list=proxy_list,
            proxy_file=args.proxy_file,
            enabled=True
        )
        logger.info(f"Proxy manager initialized with {len(proxy_manager.proxies)} proxies")

    # Initialize MongoDB (optional)
    db = MongoDB(
        uri=settings.mongo_uri,
        database=settings.mongo_db,
        collection=settings.mongo_collection
    )
    try:
        connected = await db.connect()
        if connected:
            logger.info("Connected to MongoDB")
            print("Connected to MongoDB")
        else:
            logger.warning("MongoDB connection failed - jobs won't be saved")
            print("WARNING: MongoDB connection failed - jobs won't be saved to database")
            db = None
    except Exception as e:
        logger.warning(f"MongoDB error: {e}")
        print(f"WARNING: MongoDB error - {e}")
        db = None

    try:
        # Create orchestrator
        orchestrator = Orchestrator(
            settings=settings,
            mongodb=db,
            proxy_manager=proxy_manager,
            headless=not args.headful
        )

        # Progress callback for CLI
        async def progress_callback(stage: str, current: int, total: int, message: str):
            pct = (current / total * 100) if total > 0 else 0
            print(f"\r[{stage.upper():15s}] {current:4d}/{total:4d} ({pct:5.1f}%) - {message[:50]}", end="", flush=True)

        # Run scraper
        result = await orchestrator.run(
            query=args.query,
            limit=args.limit,
            fetch_details=not args.no_details,
            progress_callback=progress_callback
        )

        # Print results
        print("\n\n" + "=" * 60)
        print("SCRAPING COMPLETE!")
        print("=" * 60)
        print(f"Query:         {result.query}")
        print(f"Jobs Found:    {result.total_found}")
        print(f"Jobs Scraped:  {result.jobs_scraped}")
        print(f"Jobs Saved:    {result.jobs_saved}")
        print(f"Errors:        {result.errors}")
        print(f"Duration:      {result.duration_seconds:.2f} seconds")

        if result.total_found > 0:
            success_rate = (result.jobs_scraped / result.total_found * 100)
            print(f"Success Rate:  {success_rate:.1f}%")

        print("=" * 60)

        # Show statistics
        print("\nStatistics:")
        orch_stats = orchestrator.stats()
        if orch_stats.get("rate_limiter"):
            rl = orch_stats["rate_limiter"]
            print(f"  Rate Limiter: {rl['total_waits']} waits, {rl['total_wait_time']:.1f}s total wait time")

        if db:
            db_stats = db.stats()
            print(f"  DB:     {db_stats['total_inserts']} inserts, {db_stats['total_updates']} updates")
            print(f"\nData saved to MongoDB:")
            print(f"  Database:   {settings.mongo_db}")
            print(f"  Collection: {settings.mongo_collection}")
        else:
            print("\nNote: MongoDB not connected - jobs not saved to database")

        return 0

    except KeyboardInterrupt:
        logger.info("Interrupted by user")
        print("\n\nScraping interrupted by user")
        return 130

    except Exception as e:
        logger.error(f"Unexpected error: {e}", exc_info=True)
        print(f"\nError: {e}")
        return 1

    finally:
        if db:
            await db.disconnect()


if __name__ == "__main__":
    try:
        exit_code = asyncio.run(main())
        sys.exit(exit_code)
    except KeyboardInterrupt:
        print("\n\nInterrupted")
        sys.exit(130)
