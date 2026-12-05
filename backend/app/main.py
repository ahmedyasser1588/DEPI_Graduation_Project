from contextlib import asynccontextmanager
import logging
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings
from app.core.database import init_mongodb, init_chromadb, close_mongodb
from app.db.seed_catalog import seed_admin_and_config, seed_agent_catalog
from app.routes import (
    base_router,
    auth_router,
    workspaces_router,
    agents_router,
    data_router,
    nlp_router,
    chat_router,
    approvals_router,
    deliverables_router,
    ops_router,
    admin_router,
)

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan: Startup and Shutdown lifecycle events."""
    logger.info("Initializing %s API services...", settings.PROJECT_NAME)
    await init_mongodb()
    try:
        await seed_agent_catalog()
        await seed_admin_and_config()
    except Exception as exc:
        logger.warning("Agent catalog / admin auto-seed skipped during startup: %s", exc)
    init_chromadb()
    yield
    logger.info("Gracefully closing %s API connections...", settings.PROJECT_NAME)
    await close_mongodb()


app = FastAPI(
    title=settings.PROJECT_NAME,
    description="Autonomous AI workforce platform (Mowuzzuf.ai) with specialized AI employees, multi-tenancy, HITL approvals, and integrated RAG.",
    version="1.0.0",
    lifespan=lifespan,
)

# Setup CORS middleware
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.CORS_ORIGINS,
    allow_origin_regex=r"https://.*\.vercel\.app",
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Mount Application Routers
app.include_router(base_router)
app.include_router(auth_router)
app.include_router(workspaces_router)
app.include_router(agents_router)
app.include_router(data_router)
app.include_router(nlp_router)
app.include_router(chat_router)
app.include_router(approvals_router)
app.include_router(deliverables_router)
app.include_router(ops_router)
app.include_router(admin_router)
