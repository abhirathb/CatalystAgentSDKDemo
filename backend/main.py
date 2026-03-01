"""
FastAPI application entry point.
Includes CORS middleware, lifespan handler, health check, and router registration.
"""

import logging
import os
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware

from backend.routers import sessions, messages, agent_stream

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    logger.info("BeanLoop API starting up")
    yield
    logger.info("BeanLoop API shutting down")


app = FastAPI(
    title="BeanLoop API",
    version="1.0.0",
    lifespan=lifespan,
)

# CORS — allow the Next.js frontend origin (and localhost for dev)
_frontend_url = os.environ.get("FRONTEND_URL", "http://localhost:3000")
app.add_middleware(
    CORSMiddleware,
    allow_origins=[_frontend_url, "http://localhost:3000"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# Routers
app.include_router(sessions.router, prefix="/api/sessions", tags=["sessions"])
app.include_router(messages.router, prefix="/api/sessions", tags=["messages"])
app.include_router(agent_stream.router)


@app.get("/health")
async def health_check():
    return {"status": "ok"}
