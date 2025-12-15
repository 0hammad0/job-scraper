"""
MongoDB operations using Motor async driver.
Handles connection, indexing, and CRUD operations for job documents.
"""

import asyncio
import re
from datetime import datetime
from typing import Any, Dict, List, Optional
from urllib.parse import quote_plus, urlparse, urlunparse

from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorCollection
from pymongo import UpdateOne
from pymongo.errors import ConnectionFailure, DuplicateKeyError

from core.logger import get_logger


def encode_mongo_uri(uri: str) -> str:
    """
    Encode username and password in MongoDB URI if they contain special characters.

    Args:
        uri: MongoDB connection URI (may have unencoded credentials)

    Returns:
        URI with properly encoded credentials
    """
    # Match scheme (mongodb:// or mongodb+srv://)
    scheme_match = re.match(r'^(mongodb(?:\+srv)?://)', uri)
    if not scheme_match:
        return uri

    scheme = scheme_match.group(1)
    rest = uri[len(scheme):]

    # Check if there's an @ symbol (indicates credentials might be present)
    if '@' not in rest:
        return uri

    # Find username (everything before first colon)
    colon_pos = rest.find(':')
    if colon_pos == -1:
        return uri

    username = rest[:colon_pos]
    after_colon = rest[colon_pos + 1:]

    # Find the host - it's after the last @ that's followed by a valid hostname
    # Look for pattern like @hostname.mongodb.net or @localhost
    # Find the last @ that precedes what looks like a host
    host_match = re.search(r'@([a-zA-Z0-9][-a-zA-Z0-9]*\.[-a-zA-Z0-9.]+|localhost)', after_colon)
    if not host_match:
        # Try simpler: find last @ and assume everything after is host
        last_at = after_colon.rfind('@')
        if last_at == -1:
            return uri
        password = after_colon[:last_at]
        host_and_rest = after_colon[last_at + 1:]
    else:
        # Find where this match starts
        at_pos = after_colon.find('@' + host_match.group(1))
        password = after_colon[:at_pos]
        host_and_rest = after_colon[at_pos + 1:]

    # URL-encode username and password
    encoded_username = quote_plus(username)
    encoded_password = quote_plus(password)

    return f"{scheme}{encoded_username}:{encoded_password}@{host_and_rest}"


class MongoDB:
    """
    Async MongoDB client for job document operations.

    Uses Motor for non-blocking database operations, supporting
    high-concurrency scraping workflows.
    """

    def __init__(
        self,
        uri: str,
        database: str,
        collection: str = "jobs"
    ):
        """
        Initialize MongoDB connection parameters.

        Args:
            uri: MongoDB connection URI
            database: Database name
            collection: Collection name for jobs
        """
        # Auto-encode credentials in URI if they contain special characters
        self.uri = encode_mongo_uri(uri)
        self.database_name = database
        self.collection_name = collection
        self.client: Optional[AsyncIOMotorClient] = None
        self.db = None
        self.collection: Optional[AsyncIOMotorCollection] = None
        self.logger = get_logger("mongodb")

        # Statistics
        self.total_inserts = 0
        self.total_updates = 0
        self.total_errors = 0

    async def connect(self) -> bool:
        """
        Establish database connection and create indexes.

        Returns:
            True if connection successful, False otherwise
        """
        try:
            self.client = AsyncIOMotorClient(
                self.uri,
                serverSelectionTimeoutMS=5000,
                connectTimeoutMS=10000
            )

            # Verify connection
            await self.client.admin.command("ping")

            self.db = self.client[self.database_name]
            self.collection = self.db[self.collection_name]

            # Create indexes for efficient queries
            await self._create_indexes()

            self.logger.info(
                f"Connected to MongoDB: {self.database_name}.{self.collection_name}"
            )
            return True

        except ConnectionFailure as e:
            self.logger.error(f"MongoDB connection failed: {e}")
            return False
        except Exception as e:
            self.logger.error(f"MongoDB error: {e}")
            return False

    async def _create_indexes(self) -> None:
        """Create indexes for common query patterns."""
        if self.collection is None:
            return

        try:
            # Unique index on job ID
            await self.collection.create_index("id", unique=True)
            # Index for time-based queries
            await self.collection.create_index("scraped_at")
            # Index for title searches
            await self.collection.create_index("title")
            # Index for company queries
            await self.collection.create_index("company_name")
            # Compound index for common filters
            await self.collection.create_index([
                ("is_remote", 1),
                ("scraped_at", -1)
            ])
            self.logger.debug("MongoDB indexes created")
        except Exception as e:
            self.logger.warning(f"Index creation warning: {e}")

    async def disconnect(self) -> None:
        """Close database connection."""
        if self.client is not None:
            self.client.close()
            self.logger.info("Disconnected from MongoDB")

    async def upsert_job(self, job: Dict[str, Any]) -> bool:
        """
        Insert or update a single job document.

        Args:
            job: Job document dictionary

        Returns:
            True if successful, False otherwise
        """
        if self.collection is None:
            self.logger.error("Not connected to database")
            return False

        try:
            job["scraped_at"] = datetime.utcnow()
            job["updated_at"] = datetime.utcnow()

            # Add timeout to prevent hanging (30 seconds)
            result = await asyncio.wait_for(
                self.collection.update_one(
                    {"id": job["id"]},
                    {"$set": job, "$setOnInsert": {"created_at": datetime.utcnow()}},
                    upsert=True
                ),
                timeout=30.0
            )

            if result.upserted_id:
                self.total_inserts += 1
            else:
                self.total_updates += 1

            return True

        except asyncio.TimeoutError:
            self.total_errors += 1
            self.logger.error(f"Upsert timeout for job {job.get('id', 'unknown')}")
            raise  # Re-raise so save_stage can handle and emit save_error
        except DuplicateKeyError:
            # Already exists, try update
            self.total_updates += 1
            return True
        except Exception as e:
            self.total_errors += 1
            self.logger.error(f"Upsert error for job {job.get('id', 'unknown')}: {e}")
            raise  # Re-raise so save_stage can handle and emit save_error

    async def upsert_many(self, jobs: List[Dict[str, Any]]) -> int:
        """
        Bulk upsert multiple job documents.

        Args:
            jobs: List of job document dictionaries

        Returns:
            Number of successfully processed documents
        """
        if self.collection is None or not jobs:
            return 0

        now = datetime.utcnow()
        operations = []

        for job in jobs:
            job["scraped_at"] = now
            job["updated_at"] = now

            operations.append(
                UpdateOne(
                    {"id": job["id"]},
                    {
                        "$set": job,
                        "$setOnInsert": {"created_at": now}
                    },
                    upsert=True
                )
            )

        try:
            result = await self.collection.bulk_write(operations, ordered=False)

            self.total_inserts += result.upserted_count
            self.total_updates += result.modified_count

            count = result.upserted_count + result.modified_count
            self.logger.info(
                f"Bulk upsert: {result.upserted_count} inserted, "
                f"{result.modified_count} updated"
            )
            return count

        except Exception as e:
            self.total_errors += len(jobs)
            self.logger.error(f"Bulk upsert error: {e}")
            return 0

    async def job_exists(self, job_id: str) -> bool:
        """Check if a job already exists in the database."""
        if self.collection is None:
            return False

        try:
            doc = await self.collection.find_one({"id": job_id}, {"_id": 1})
            return doc is not None
        except Exception:
            return False

    async def get_job(self, job_id: str) -> Optional[Dict[str, Any]]:
        """
        Retrieve a job by its ID.

        Args:
            job_id: Job identifier

        Returns:
            Job document or None if not found
        """
        if self.collection is None:
            return None

        try:
            doc = await self.collection.find_one({"id": job_id})
            if doc:
                doc["_id"] = str(doc["_id"])  # Convert ObjectId to string
            return doc
        except Exception as e:
            self.logger.error(f"Get job error: {e}")
            return None

    async def get_recent_jobs(
        self,
        limit: int = 100,
        query: Optional[str] = None,
        skip: int = 0
    ) -> List[Dict[str, Any]]:
        """
        Get recently scraped jobs.

        Args:
            limit: Maximum number of jobs to return
            query: Optional search query for title
            skip: Number of documents to skip (for pagination)

        Returns:
            List of job documents
        """
        if self.collection is None:
            return []

        try:
            filter_query = {}
            if query:
                filter_query["title"] = {"$regex": query, "$options": "i"}

            cursor = self.collection.find(filter_query).sort(
                "scraped_at", -1
            ).skip(skip).limit(limit)

            jobs = []
            async for doc in cursor:
                doc["_id"] = str(doc["_id"])
                jobs.append(doc)

            return jobs

        except Exception as e:
            self.logger.error(f"Get recent jobs error: {e}")
            return []

    async def count_jobs(self, query: Optional[str] = None) -> int:
        """Get total count of jobs in collection."""
        if self.collection is None:
            return 0

        try:
            filter_query = {}
            if query:
                filter_query["title"] = {"$regex": query, "$options": "i"}
            return await self.collection.count_documents(filter_query)
        except Exception:
            return 0

    async def delete_job(self, job_id: str) -> bool:
        """Delete a job by ID."""
        if self.collection is None:
            return False

        try:
            result = await self.collection.delete_one({"id": job_id})
            return result.deleted_count > 0
        except Exception as e:
            self.logger.error(f"Delete job error: {e}")
            return False

    async def delete_many_jobs(self, job_ids: List[str]) -> int:
        """
        Delete multiple jobs by their IDs.

        Args:
            job_ids: List of job IDs to delete

        Returns:
            Number of deleted documents
        """
        if self.collection is None or not job_ids:
            return 0

        try:
            result = await self.collection.delete_many({"id": {"$in": job_ids}})
            self.logger.info(f"Deleted {result.deleted_count} jobs")
            return result.deleted_count
        except Exception as e:
            self.logger.error(f"Delete many jobs error: {e}")
            return 0

    async def delete_all_jobs(self) -> int:
        """
        Delete all jobs from the collection.

        Returns:
            Number of deleted documents
        """
        if self.collection is None:
            return 0

        try:
            result = await self.collection.delete_many({})
            self.logger.info(f"Deleted all {result.deleted_count} jobs")
            return result.deleted_count
        except Exception as e:
            self.logger.error(f"Delete all jobs error: {e}")
            return 0

    async def delete_old_jobs(self, days: int = 30) -> int:
        """
        Delete jobs older than specified days.

        Args:
            days: Age threshold in days

        Returns:
            Number of deleted documents
        """
        if self.collection is None:
            return 0

        try:
            from datetime import timedelta
            cutoff = datetime.utcnow() - timedelta(days=days)
            result = await self.collection.delete_many({
                "scraped_at": {"$lt": cutoff}
            })
            self.logger.info(f"Deleted {result.deleted_count} old jobs")
            return result.deleted_count
        except Exception as e:
            self.logger.error(f"Delete old jobs error: {e}")
            return 0

    def stats(self) -> dict:
        """Get database statistics."""
        return {
            "total_inserts": self.total_inserts,
            "total_updates": self.total_updates,
            "total_errors": self.total_errors,
            "database": self.database_name,
            "collection": self.collection_name
        }
