import logging
import os
from pymongo import ASCENDING, IndexModel
from app.database.connection import get_database, db_instance

logger = logging.getLogger("conferly.indexes")

async def _replace_legacy_index_if_needed(collection, index_name: str, expected_partial: dict):
    """Drops a legacy index with `index_name` if its options conflict (e.g. old sparse vs partialFilterExpression)."""
    try:
        info = await collection.index_information()
        existing = info.get(index_name)
        if existing and existing.get("partialFilterExpression") != expected_partial:
            await collection.drop_index(index_name)
            logger.info(
                "Dropped legacy conflicting index '%s' on '%s' before recreating with partialFilterExpression.",
                index_name,
                collection.name,
            )
    except Exception as exc:
        logger.warning("Could not inspect/drop legacy index '%s' on '%s': %s", index_name, collection.name, exc)


async def _ensure_collection_indexes(collection, models):
    try:
        await collection.create_indexes(models)
    except Exception as exc:
        logger.warning("Note on index creation for '%s': %s", collection.name, exc)


async def init_indexes():
    """Initializes unique and query indexes for all MongoDB collections."""
    db = get_database()
    is_mock_db = (
        os.getenv("APP_ENV", "").lower() == "test"
        or "mock" in os.getenv("MONGODB_URI", "").lower()
        or "mongomock" in repr(db).lower()
        or "mongomock" in repr(db_instance.client).lower()
    )
    
    try:
        # Users Collection
        await _ensure_collection_indexes(db["users"], [
            IndexModel([("id", ASCENDING)], sparse=True),
            IndexModel([("email", ASCENDING)], unique=True, sparse=True),
            IndexModel([("username", ASCENDING)], unique=True, sparse=True),
            IndexModel([("rollNumber", ASCENDING)], unique=True, sparse=True),
            IndexModel([("role", ASCENDING)]),
            IndexModel([("status", ASCENDING)]),
        ])
        
        # Academic Years
        await _ensure_collection_indexes(db["academic_years"], [
            IndexModel([("id", ASCENDING)], sparse=True),
            IndexModel([("year", ASCENDING)], unique=True),
            IndexModel([("status", ASCENDING)]),
        ])
        
        # Class Sections
        await _ensure_collection_indexes(db["sections"], [
            IndexModel([("id", ASCENDING)], sparse=True),
            IndexModel([("academicYear", ASCENDING), ("sectionName", ASCENDING)], unique=True),
            IndexModel([("sectionName", ASCENDING)]),
            IndexModel([("status", ASCENDING)]),
        ])
        
        # Coordinators
        await _ensure_collection_indexes(db["coordinators"], [
            IndexModel([("id", ASCENDING)], sparse=True),
            IndexModel([("email", ASCENDING)], unique=True),
            IndexModel([("assignedSections", ASCENDING)]),
            IndexModel([("status", ASCENDING)]),
        ])
        
        # Students
        await _ensure_collection_indexes(db["students"], [
            IndexModel([("id", ASCENDING)], sparse=True),
            IndexModel([("rollNumber", ASCENDING)], unique=True),
            IndexModel([("email", ASCENDING)], unique=True),
            IndexModel([("section", ASCENDING)]),
            IndexModel([("academicYear", ASCENDING)]),
            IndexModel([("section", ASCENDING), ("academicYear", ASCENDING)]),
            IndexModel([("status", ASCENDING)]),
        ])
        
        # Conferences
        await _ensure_collection_indexes(db["conferences"], [
            IndexModel([("id", ASCENDING)], sparse=True),
            IndexModel([("fullName", ASCENDING), ("shortName", ASCENDING)], unique=True),
            IndexModel([("deadline", ASCENDING)]),
            IndexModel([("status", ASCENDING)]),
            IndexModel([("scope", ASCENDING)]),
            IndexModel([("targetSections", ASCENDING)]),
        ])
        
        # Applications (Unique student-conference pair & unique team-conference pair)
        team_partial = {"teamId": {"$type": "string"}}
        if not is_mock_db:
            await _replace_legacy_index_if_needed(db["applications"], "conferenceId_1_teamId_1", team_partial)

        team_conf_app_index = (
            IndexModel([("conferenceId", ASCENDING), ("teamId", ASCENDING)])
            if is_mock_db
            else IndexModel(
                [("conferenceId", ASCENDING), ("teamId", ASCENDING)],
                unique=True,
                partialFilterExpression=team_partial,
            )
        )
        await _ensure_collection_indexes(db["applications"], [
            IndexModel([("conferenceId", ASCENDING), ("rollNumber", ASCENDING)], unique=True),
            team_conf_app_index,
            IndexModel([("teamId", ASCENDING)]),
            IndexModel([("conferenceId", ASCENDING), ("status", ASCENDING)]),
            IndexModel([("conferenceId", ASCENDING)]),
            IndexModel([("studentId", ASCENDING)]),
            IndexModel([("status", ASCENDING)]),
        ])
        
        # Notifications
        await _ensure_collection_indexes(db["notifications"], [
            IndexModel([("userId", ASCENDING)]),
            IndexModel([("conferenceId", ASCENDING)]),
            IndexModel([("createdAt", ASCENDING)]),
        ])
        
        # Base Papers Collection (Unique normalizedTitle + unique teamId when mapped)
        if not is_mock_db:
            await _replace_legacy_index_if_needed(db["base_papers"], "teamId_1", team_partial)

        team_paper_index = (
            IndexModel([("teamId", ASCENDING)])
            if is_mock_db
            else IndexModel(
                [("teamId", ASCENDING)],
                unique=True,
                partialFilterExpression=team_partial,
            )
        )
        await _ensure_collection_indexes(db["base_papers"], [
            IndexModel([("normalizedTitle", ASCENDING)], unique=True),
            IndexModel([("rollNumber", ASCENDING)], unique=True),
            IndexModel([("paperId", ASCENDING)], unique=True),
            team_paper_index,
            IndexModel([("studentId", ASCENDING)]),
            IndexModel([("section", ASCENDING)]),
            IndexModel([("academicYear", ASCENDING)]),
        ])

        # Teams Collection
        await _ensure_collection_indexes(db["teams"], [
            IndexModel([("teamId", ASCENDING)], unique=True),
            IndexModel([("normalizedTeamName", ASCENDING)], unique=True),
            IndexModel([("serialNumber", ASCENDING)]),
            IndexModel([("section", ASCENDING)]),
            IndexModel([("sections", ASCENDING)]),
            IndexModel([("memberRolls", ASCENDING)]),
        ])

        # Team Members Mapping Collection (Each student roll number maps to at most one team)
        await _ensure_collection_indexes(db["team_members"], [
            IndexModel([("mappingId", ASCENDING)], unique=True),
            IndexModel([("rollNumber", ASCENDING)], unique=True),
            IndexModel([("teamId", ASCENDING)]),
            IndexModel([("studentId", ASCENDING)], sparse=True),
        ])

        # Team Paper Tracking Collection
        await _ensure_collection_indexes(db["team_paper_tracking"], [
            IndexModel([("trackingId", ASCENDING)], unique=True),
            IndexModel([("teamId", ASCENDING)], unique=True),
            IndexModel([("paperId", ASCENDING)], sparse=True),
            IndexModel([("selectedConferenceId", ASCENDING)], sparse=True),
            IndexModel([("section", ASCENDING)]),
        ])

        # OTPs (with TTL auto-expiry)
        await _ensure_collection_indexes(db["otps"], [
            IndexModel([("email", ASCENDING), ("purpose", ASCENDING)]),
            IndexModel([("createdAt", ASCENDING)]),
            IndexModel([("expiresAt", ASCENDING)], expireAfterSeconds=0),
        ])

        # Password Reset Tokens (Single-use, short-lived)
        await _ensure_collection_indexes(db["password_reset_tokens"], [
            IndexModel([("resetToken", ASCENDING)], unique=True),
            IndexModel([("email", ASCENDING)]),
            IndexModel([("expiresAt", ASCENDING)], expireAfterSeconds=0),
        ])
        
        logger.info("Successfully verified and created all MongoDB collection indexes")
    except Exception as e:
        logger.warning(f"Note on index creation: {e}")
