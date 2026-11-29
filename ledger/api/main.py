"""Application factory.

Run:  uvicorn ledger.api.main:app --reload     ->  http://127.0.0.1:8000/docs
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI

from .. import __version__
from .. import repository as repo
from ..ai.registry import ModelRegistry
from ..config import Settings, get_settings
from ..db import make_session_factory
from ..pipeline import Pipeline
from ..synthetic import generate
from . import routes_analytics, routes_baskets, routes_landings, routes_records, routes_reports, routes_system

log = logging.getLogger("ledger")


def create_app(settings: Settings | None = None, models: ModelRegistry | None = None) -> FastAPI:
    settings = settings or get_settings()

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.settings = settings
        app.state.session_factory = make_session_factory(settings.database_url)
        app.state.models = models or ModelRegistry(settings)
        app.state.pipeline = Pipeline(app.state.models)
        if settings.seed_synthetic:
            with app.state.session_factory() as s:
                if repo.count_records(s, synthetic=True) == 0:
                    rows = generate()
                    repo.bulk_insert(s, rows)
                    s.commit()
                    log.info("Seeded %d synthetic records", len(rows))
        yield

    app = FastAPI(title="MOAI Catch Ledger API", version=__version__, lifespan=lifespan,
                  description="Capture -> AI processing -> collector approval -> verified records -> analytics. "
                              "See /models for the model used at each processing stage.")
    for r in (routes_system, routes_reports, routes_baskets, routes_records, routes_analytics, routes_landings):
        app.include_router(r.router)
    return app


app = create_app()
