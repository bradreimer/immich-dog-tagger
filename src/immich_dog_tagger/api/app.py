import logging
import threading
from contextlib import asynccontextmanager

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

# uvicorn configures its own "uvicorn"/"uvicorn.access" loggers but never
# the root logger, so without this every `logging.getLogger(__name__).info(...)`
# call throughout the app (pipeline batch progress, classification/scan
# summaries, scheduler activity, ...) is silently dropped instead of
# reaching `docker logs` (issue #103).
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
)

from immich_dog_tagger.api.auth import AuthMiddleware
from immich_dog_tagger.api.routes import (
    accounts,
    auth,
    classifications,
    crops,
    diagnostics,
    dogs,
    embedding_examples,
    health,
    insights,
    jobs,
    library,
    metrics,
    photo_lookup,
    review,
    schedules,
    settings,
)
from immich_dog_tagger.config import ConfigError, load_config
from immich_dog_tagger.database import SchemaTooNewError
from immich_dog_tagger.services.accounts import AccountService
from immich_dog_tagger.services.backup import BackupError
from immich_dog_tagger.services.job_recovery import recover_interrupted_jobs
from immich_dog_tagger.services.scheduler_loop import SchedulerHealth, run_scheduler
from immich_dog_tagger.version import get_version


@asynccontextmanager
async def lifespan(app: FastAPI):
    from immich_dog_tagger.api.dependencies import get_engine

    try:
        config = load_config()
    except ConfigError as e:
        logging.getLogger(__name__).critical("Configuration error: %s", e)
        raise SystemExit(1) from None

    if not config.app_password:
        logging.getLogger(__name__).warning(
            "No password is set, so anyone who can reach this server can use it. Set "
            "APP_PASSWORD to require one. See docs/deployment.md."
        )

    try:
        engine = get_engine()
    except (SchemaTooNewError, BackupError) as e:
        logging.getLogger(__name__).critical("Can't open the database: %s", e)
        raise SystemExit(1) from None

    with Session(engine) as session:
        recover_interrupted_jobs(session)
        # Issue #346: registers/upserts an ImmichAccount row per
        # Config.accounts entry and backfills any pre-existing Asset onto
        # the default account -- once per process start, before the
        # scheduler thread or any request can read PipelineJob/Schedule
        # account_id or resolve an account to a client.
        AccountService(session).sync_from_config(config)

    scheduler_health = SchedulerHealth()
    stop_event = threading.Event()
    thread = threading.Thread(
        target=run_scheduler,
        args=(engine, config, scheduler_health, stop_event),
        daemon=True,
        name="immich-dog-tagger-scheduler",
    )
    thread.start()
    app.state.scheduler_health = scheduler_health
    yield
    stop_event.set()
    thread.join(timeout=10)


def create_app() -> FastAPI:
    app = FastAPI(
        title="Immich Dog Tagger API",
        version=get_version(),
        lifespan=lifespan,
    )

    # Added before CORS so that CORS wraps it, and a 401 still carries CORS headers.
    app.add_middleware(AuthMiddleware)

    app.add_middleware(
        CORSMiddleware,
        allow_origins=[
            "http://localhost:5173",
        ],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    app.include_router(accounts.router)
    app.include_router(auth.router)
    app.include_router(classifications.router)
    app.include_router(crops.router)
    app.include_router(diagnostics.router)
    app.include_router(dogs.router)
    app.include_router(embedding_examples.router)
    app.include_router(health.router)
    app.include_router(insights.router)
    app.include_router(jobs.router)
    app.include_router(library.router)
    app.include_router(metrics.router)
    app.include_router(photo_lookup.router)
    app.include_router(review.router)
    app.include_router(schedules.router)
    app.include_router(settings.router)

    return app


app = create_app()
