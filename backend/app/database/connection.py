import logging
import os
import asyncio
from motor.motor_asyncio import AsyncIOMotorClient, AsyncIOMotorDatabase, AsyncIOMotorGridFSBucket
from app.core.config import settings

try:
    import certifi
    CA_FILE = certifi.where()
except ImportError:
    CA_FILE = None

logger = logging.getLogger("conferly.database")

class Database:
    client = None
    db = None
    gridfs = None

db_instance = Database()

_shared_mock_client = None

async def connect_to_mongo():
    """Initializes the MongoDB connection strictly using MONGODB_URI from .env."""
    global _shared_mock_client
    uri = os.environ.get("MONGODB_URI") or settings.MONGODB_URI
    is_test_env = os.environ.get("APP_ENV", settings.APP_ENV).lower() == "test"
    masked_uri = uri.split('@')[-1] if '@' in uri else uri
    logger.info(f"Connecting to MongoDB using URI from .env: {masked_uri}")
    
    if is_test_env or uri.startswith("mongodb+mock://") or uri.startswith("mongomock://"):
        try:
            from mongomock_motor import AsyncMongoMockClient
            if _shared_mock_client is None:
                _shared_mock_client = AsyncMongoMockClient()
            db_instance.client = _shared_mock_client
            db_instance.db = db_instance.client[settings.MONGODB_DATABASE]
            db_instance.gridfs = None
            logger.info("Connected to Mock In-Memory MongoDB (Testing mode)")
            return
        except ImportError:
            logger.warning("mongomock_motor not installed, falling back to standard Motor client")
            
    last_err = None
    for attempt in range(1, 3):
        try:
            client_kwargs = {
                "serverSelectionTimeoutMS": 20000,
                "connectTimeoutMS": 20000,
                "maxPoolSize": 50,
                "minPoolSize": 5,
                "retryWrites": True,
                "uuidRepresentation": "standard"
            }
            if CA_FILE and ("mongodb+srv" in uri or "ssl=true" in uri.lower()):
                client_kwargs["tlsCAFile"] = CA_FILE

            client = AsyncIOMotorClient(uri, **client_kwargs)
            await client.admin.command("ping")
            db_instance.client = client
            db_instance.db = client[settings.MONGODB_DATABASE]
            try:
                db_instance.gridfs = AsyncIOMotorGridFSBucket(db_instance.db)
            except Exception:
                db_instance.gridfs = None
            logger.info(f"Successfully connected to MongoDB database '{settings.MONGODB_DATABASE}' from .env URI")
            return
        except Exception as e:
            last_err = e
            logger.warning(f"MongoDB connection attempt {attempt}/2 failed for '{masked_uri}': {e}")
            if attempt < 2:
                await asyncio.sleep(1.5)

    allow_mock_fallback = os.environ.get("ALLOW_MOCK_DB_FALLBACK", "").lower() == "true"
    if allow_mock_fallback:
        from mongomock_motor import AsyncMongoMockClient
        if _shared_mock_client is None:
            _shared_mock_client = AsyncMongoMockClient()
        db_instance.client = _shared_mock_client
        db_instance.db = db_instance.client[settings.MONGODB_DATABASE]
        db_instance.gridfs = None
        logger.warning("ALLOW_MOCK_DB_FALLBACK=true enabled; using in-memory mock database.")
        return

    logger.error(
        "CRITICAL: Failed to connect to MongoDB Atlas ('%s'). Refusing to fall back to an empty mock database so real data is never hidden.",
        masked_uri,
    )
    raise last_err

async def close_mongo_connection():
    """Closes MongoDB connection."""
    if db_instance.client:
        try:
            db_instance.client.close()
        except Exception:
            pass
        logger.info("Closed MongoDB connection")

def get_database():
    """Returns the current MongoDB database instance."""
    if db_instance.db is None:
        raise RuntimeError("Database not initialized. Please call connect_to_mongo() first.")
    return db_instance.db

def get_gridfs():
    """Returns the current GridFS bucket for screenshot file storage."""
    return db_instance.gridfs


async def run_in_transaction(callback):
    """
    Executes an async database operation inside a MongoDB transaction when supported
    (e.g. Atlas replica sets), falling back cleanly on standalone/mock engines.
    """
    client = db_instance.client
    if client is not None and "mongomock" in repr(client).lower():
        return await callback(None)

    if client is not None and hasattr(client, "start_session"):
        try:
            async with await client.start_session() as session:
                try:
                    async with session.start_transaction():
                        return await callback(session)
                except Exception as tx_err:
                    err_text = str(tx_err).lower()
                    if isinstance(tx_err, NotImplementedError) or any(
                        token in err_text
                        for token in [
                            "transaction numbers are only allowed",
                            "not supported",
                            "does not support",
                            "replica set",
                            "mongos",
                            "notimplemented",
                            "sessions",
                        ]
                    ):
                        logger.debug("MongoDB transactions unsupported in current engine; running without session: %s", tx_err)
                        return await callback(None)
                    raise
        except Exception as sess_err:
            err_text = str(sess_err).lower()
            if isinstance(sess_err, NotImplementedError) or any(
                token in err_text
                for token in ["start_session", "notimplemented", "replica set", "transaction", "does not support", "sessions"]
            ):
                return await callback(None)
            raise
    return await callback(None)
