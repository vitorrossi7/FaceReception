import asyncio
from contextlib import asynccontextmanager, suppress
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from sqlmodel import Session

from app.database import initialize_database, make_engine
from app.routers import admin, auth, biometrics, reception, totem, visitors
from app.settings import Settings


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or Settings()

    def prune(engine):
        with Session(engine) as db:
            biometrics.purge(db)
            db.commit()

    async def retention(engine):
        while True:
            await asyncio.sleep(3600)
            await asyncio.to_thread(prune, engine)

    @asynccontextmanager
    async def lifespan(api: FastAPI):
        api.state.biometric_cipher = biometrics.cipher(settings) if settings.facial_habilitado else None
        engine = make_engine(settings.database_path, settings.facial_habilitado)
        cleanup = None
        try:
            initialize_database(engine)
            api.state.engine = engine
            await asyncio.to_thread(prune, engine)
            cleanup = asyncio.create_task(retention(engine))
            yield
        finally:
            if cleanup is not None:
                cleanup.cancel()
                with suppress(asyncio.CancelledError):
                    await cleanup
            engine.dispose()

    api = FastAPI(title="FaceReception", version="2.0.0", lifespan=lifespan)
    api.state.settings = settings
    api.include_router(auth.router)
    api.include_router(visitors.router)
    api.include_router(admin.router)
    api.include_router(reception.router)
    api.include_router(totem.router)
    api.include_router(biometrics.router)
    root = Path(__file__).resolve().parent

    @api.get("/", include_in_schema=False)
    @api.get("/totem", include_in_schema=False)
    def interface():
        return FileResponse(root / "web" / "index.html")

    @api.get("/assets/rosto.css", include_in_schema=False)
    def shared_styles():
        return FileResponse(root / "style.css", media_type="text/css")

    @api.get("/assets/matcher.mjs", include_in_schema=False)
    def shared_matcher():
        return FileResponse(root / "matcher.mjs", media_type="text/javascript")

    @api.get("/configuracao", include_in_schema=False)
    def configuration():
        return {"facial_habilitado": settings.facial_habilitado}

    if settings.facial_habilitado:
        for route, folder in (("modelos", "models"), ("vendor", "vendor")):
            directory = root / folder
            if directory.is_dir():
                api.mount(f"/facial/{route}", StaticFiles(directory=directory), name=f"facial_{route}")

    api.mount("/assets", StaticFiles(directory=root / "web"), name="assets")

    @api.middleware("http")
    async def disable_sensitive_caching(request: Request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["Permissions-Policy"] = (
            "camera=(self), microphone=()" if settings.facial_habilitado else "camera=(), microphone=()"
        )
        response.headers["Content-Security-Policy"] = "frame-ancestors 'none'"
        return response

    @api.exception_handler(RequestValidationError)
    async def validation_error(_request: Request, error: RequestValidationError):
        # Avoid echoing rejected input, such as passwords or biometric payloads.
        detail = []
        for item in error.errors():
            location = item["loc"][:1] if item["type"] == "extra_forbidden" else item["loc"][:2]
            detail.append({"loc": list(location), "type": item["type"]})
        return JSONResponse(status_code=422, content={"detail": detail})

    @api.get("/health", tags=["Sistema"])
    def health():
        return {"status": "ok"}

    return api
