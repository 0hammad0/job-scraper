"""
Save stage for the pipeline.
Saves job details to MongoDB with batch processing.
"""

import asyncio
from datetime import datetime
from typing import Any, Callable, Dict, List, Optional

from core.logger import get_logger
from db.mongo import MongoDB

from .base import BaseStage, QueueItem


logger = get_logger("save_stage")


class SaveStage(BaseStage):
    """
    Save stage that persists job details to MongoDB.

    - Receives job details from details stage
    - Saves to MongoDB (individual or batch)
    - Runs 2 workers for parallel saves
    """

    def __init__(
        self,
        mongodb: Optional[MongoDB] = None,
        num_workers: int = 2,
        broadcast_callback: Optional[Callable] = None
    ):
        """
        Initialize the save stage.

        Args:
            mongodb: MongoDB connection
            num_workers: Number of parallel workers
            broadcast_callback: Callback for broadcasting events
        """
        super().__init__(
            name="save",
            num_workers=num_workers,
            max_retries=3,
            broadcast_callback=broadcast_callback
        )

        self.db = mongodb

    def set_mongodb(self, mongodb: MongoDB) -> None:
        """Set the MongoDB connection."""
        self.db = mongodb

    async def process(self, item: QueueItem) -> Dict[str, Any]:
        """
        Process a job detail and save to database.

        Args:
            item: Queue item containing job detail data

        Returns:
            Result dict with save status
        """
        job_id = item.data.get("job_id", "")
        title = item.data.get("title", "Unknown")
        company = item.data.get("company", "Unknown")

        self.logger.debug(f"Saving job: {title} at {company}")

        await self._emit_event("save_start", {
            "item_id": item.id,
            "job_id": job_id,
            "title": title,
            "company": company
        })

        # If no database, skip saving but still mark as complete
        if not self.db:
            self.logger.warning("No database configured, skipping save")
            item.metadata["saved"] = False
            item.metadata["reason"] = "no_database"

            await self._emit_event("save_skipped", {
                "item_id": item.id,
                "job_id": job_id,
                "reason": "No database configured"
            })

            return {
                "job_id": job_id,
                "saved": False,
                "reason": "no_database"
            }

        # Get the raw job data for saving (make a copy to avoid mutation)
        raw_data = dict(item.data.get("raw_data", item.data))

        # Ensure "id" field exists (handle job_id vs id mismatch)
        if "id" not in raw_data and "job_id" in raw_data:
            raw_data["id"] = raw_data["job_id"]
        elif "id" not in raw_data:
            raw_data["id"] = job_id

        # Ensure required fields exist
        if not raw_data.get("id"):
            self.logger.error(f"No job ID found for item {item.id}")
            raise ValueError(f"Missing job ID for save operation")

        # Add metadata
        raw_data["scraped_at"] = datetime.utcnow().isoformat()
        raw_data["search_query"] = item.data.get("search_query")

        # Ensure source is set correctly - check multiple places
        # Priority: item.data["source"] > raw_data["source"] > detect from URL > "dice"
        source = item.data.get("source")
        if not source:
            source = raw_data.get("source")
        if not source:
            # Try to detect from detail_url
            detail_url = item.data.get("detail_url") or raw_data.get("detail_url", "")
            if "linkedin.com" in detail_url:
                source = "linkedin"
            elif "indeed.com" in detail_url:
                source = "indeed"
            elif "glassdoor.com" in detail_url:
                source = "glassdoor"
            elif "ziprecruiter.com" in detail_url:
                source = "ziprecruiter"
            else:
                source = "dice"
        raw_data["source"] = source
        self.logger.debug(f"Job {job_id} source set to: {source}")

        # Ensure title, company, location are updated from item.data (may have been re-extracted)
        if item.data.get("title"):
            raw_data["title"] = item.data["title"]
        if item.data.get("company"):
            raw_data["company_name"] = item.data["company"]
        if item.data.get("location"):
            raw_data["location"] = item.data["location"]
        if item.data.get("description"):
            raw_data["description"] = item.data["description"]
        if item.data.get("skills"):
            raw_data["skills"] = item.data["skills"]

        self.logger.info(f"Saving job {raw_data['id']}: {title}")

        # Save to MongoDB
        try:
            result = await self.db.upsert_job(raw_data)

            item.metadata["saved"] = True
            item.metadata["db_id"] = str(result) if result else None

            await self._emit_event("save_complete", {
                "item_id": item.id,
                "job_id": job_id,
                "title": title,
                "db_id": item.metadata["db_id"],
                "search_item_id": item.data.get("search_item_id"),
                "source": item.data.get("source", "dice"),
                # Include full job data for frontend display
                "job": {
                    "id": job_id,
                    "title": title,
                    "company_name": company,
                    "location": item.data.get("location"),
                    "salary": item.data.get("salary"),
                    "description": item.data.get("description", ""),
                    "skills": item.data.get("skills", []),
                    "detail_url": item.data.get("detail_url", ""),
                    "is_remote": item.data.get("is_remote", False),
                    "employment_type": item.data.get("employment_type"),
                    "posted_date": item.data.get("posted_date"),
                    "scraped_at": raw_data.get("scraped_at"),
                    "source": item.data.get("source", "dice"),
                }
            })

            return {
                "job_id": job_id,
                "title": title,
                "saved": True,
                "db_id": item.metadata["db_id"]
            }

        except Exception as e:
            self.logger.error(f"Save error for {job_id}: {e}")

            await self._emit_event("save_error", {
                "item_id": item.id,
                "job_id": job_id,
                "error": str(e),
                "search_item_id": item.data.get("search_item_id")
            })

            raise

    async def save_batch(self, items: List[Dict[str, Any]]) -> int:
        """
        Save multiple jobs in a batch.

        Args:
            items: List of job data dicts

        Returns:
            Number of jobs saved
        """
        if not self.db:
            return 0

        try:
            count = await self.db.upsert_many(items)
            return count
        except Exception as e:
            self.logger.error(f"Batch save error: {e}")
            raise
