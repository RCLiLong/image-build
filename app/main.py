"""Wolfi Image Builder — FastAPI 入口。"""
from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from . import auth, builder, config, db, packages
from .routes_access import router as access_router
from .routes_auth import config_router, router as auth_router
from .routes_builds import df_router as dockerfiles_router
from .routes_builds import router as builds_router
from .routes_inspect import router as inspect_router
from .routes_registry import router as registry_router
from .routes_settings import router as settings_router
from .routes_users import router as users_router

STATIC_DIR = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(_app: FastAPI):
    db.init_db(auth.hash_password)
    packages.load()
    builder.init_executor()
    yield


app = FastAPI(
    title=f"{config.APP_NAME} API",
    version=config.APP_VERSION,
    lifespan=lifespan,
)

app.include_router(auth_router)
app.include_router(config_router)
app.include_router(users_router)
app.include_router(builds_router)
app.include_router(dockerfiles_router)
app.include_router(registry_router)
app.include_router(settings_router)
app.include_router(access_router)
app.include_router(inspect_router)


@app.get("/api/health")
def health():
    return {
        "status": "ok",
        "app": config.APP_NAME,
        "version": config.APP_VERSION,
    }


app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")


@app.get("/")
def index():
    return FileResponse(str(STATIC_DIR / "index.html"))
