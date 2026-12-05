import inspect
import logging
from typing import Any
import beanie
from beanie import init_beanie

from app.core.config import settings
from app.models import ALL_DOCUMENT_MODELS

logger = logging.getLogger(__name__)


def _create_async_mongo_client(url: str) -> Any:
    """Uses PyMongo AsyncMongoClient for Beanie 2.x+, falling back to Motor for Beanie 1.x."""
    beanie_major = int(str(getattr(beanie, "__version__", "1")).split(".")[0])
    if beanie_major >= 2:
        from pymongo import AsyncMongoClient

        return AsyncMongoClient(url)

    from motor.motor_asyncio import AsyncIOMotorClient

    return AsyncIOMotorClient(url)


class DatabaseManager:
    client: Any = None
    chroma_client = None

db_manager = DatabaseManager()


async def init_mongodb():
    """Initialize MongoDB connection and Beanie ODM with all document models."""
    logger.info("Connecting to MongoDB at: %s", settings.MONGODB_URL)
    db_manager.client = _create_async_mongo_client(settings.MONGODB_URL)
    database = db_manager.client[settings.MONGODB_DB_NAME]

    await init_beanie(
        database=database,
        document_models=ALL_DOCUMENT_MODELS
    )
    logger.info("MongoDB & Beanie ODM successfully initialized.")


def init_chromadb():
    """Initialize ChromaDB client for vector storage and RAG (lazy import)."""
    logger.info("Connecting to ChromaDB at %s:%s", settings.CHROMA_HOST, settings.CHROMA_PORT)
    try:
        import chromadb
        from chromadb.config import Settings as ChromaSettings
    except Exception as e:
        logger.warning("ChromaDB import skipped (%s).", e)
        return

    try:
        db_manager.chroma_client = chromadb.HttpClient(
            host=settings.CHROMA_HOST,
            port=settings.CHROMA_PORT,
            settings=ChromaSettings(anonymized_telemetry=False)
        )
        logger.info("ChromaDB HTTP Client initialized.")
    except Exception as e:
        logger.warning("Could not connect to ChromaDB HTTP Server directly (%s). Using local persistent fallback if needed.", e)
        db_manager.chroma_client = chromadb.PersistentClient(path="./chroma_data")


async def close_mongodb():
    """Close MongoDB connections."""
    if db_manager.client:
        close_result = db_manager.client.close()
        if inspect.isawaitable(close_result):
            await close_result
        logger.info("MongoDB connection closed.")
