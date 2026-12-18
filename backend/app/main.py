"""HisabAI FastAPI application factory."""
from fastapi import Depends, FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session
from app.api.v1.endpoints.health import _health
from app.api.v1.router import api_router
from app.core.config import settings
from app.core.exceptions import register_exception_handlers
from app.core.logging import setup_logging
from app.db.session import get_db

def create_app() -> FastAPI:
    setup_logging()
    app = FastAPI(title="HisabAI API", version="0.1.0",
                  description="AI-Powered Finance Operations SaaS for SMEs")
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origin_list,
                       allow_credentials=True, allow_methods=["*"], allow_headers=["*"])
    register_exception_handlers(app)
    app.include_router(api_router, prefix=settings.api_v1_prefix)

    @app.get("/health", tags=["health"])
    def root_health(db: Session = Depends(get_db)) -> dict:
        return _health(db)

    @app.get("/", tags=["health"])
    def root() -> dict:
        return {"app": "HisabAI", "docs": "/docs", "health": "/api/v1/health"}
    return app

app = create_app()
