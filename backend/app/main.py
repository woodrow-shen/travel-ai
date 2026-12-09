from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app.api.v1 import router as api_v1_router
from app.clients.rapidapi_base import QuotaExceededError
from app.config import settings
from app.db.session import engine
from app.i18n import t
from app.middleware.locale import LocaleMiddleware


@asynccontextmanager
async def lifespan(app: FastAPI):
    yield
    await engine.dispose()


def create_app() -> FastAPI:
    app = FastAPI(
        title="Travel-AI",
        description="Intelligent travel aggregation platform",
        version="0.1.0",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[settings.FRONTEND_URL],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.add_middleware(LocaleMiddleware)

    app.include_router(api_v1_router, prefix="/api/v1")

    @app.exception_handler(QuotaExceededError)
    async def quota_exceeded_handler(request: Request, exc: QuotaExceededError) -> JSONResponse:
        """RapidAPI quota used up: say so instead of returning an empty result list."""
        locale = getattr(request.state, "locale", None)
        return JSONResponse(
            status_code=503,
            content={"detail": t("search.quota_exceeded", locale), "code": "quota_exceeded"},
            headers={"Retry-After": "3600"},  # matches the client's 429 backoff
        )

    if settings.ADMIN_ENABLED:
        from app.admin import setup_admin

        setup_admin(app, engine)

    @app.get("/health")
    async def health():
        return {"status": "ok"}

    return app


app = create_app()
