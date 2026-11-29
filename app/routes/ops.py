"""Health, readiness and metrics."""

from fastapi import FastAPI, Response
from prometheus_client import CONTENT_TYPE_LATEST, generate_latest
from sqlalchemy import text

from app.api_common import (
    DEBUG_BUFFER_ENTRIES,
)
from app.context import Context
from app.schemas import (
    HealthOut,
)


def add_routes(app: FastAPI, c: Context) -> None:
    debug_buffer = c.debug_buffer
    engine = c.engine
    settings = c.settings

    # ------------------------------------------------------------- endpoints

    @app.get("/health", response_model=HealthOut, tags=["ops"])
    def health() -> HealthOut:
        return HealthOut(status="ok", bugs=sorted(settings.bugs))

    @app.get("/ready", include_in_schema=False)
    def ready() -> dict[str, str]:
        """Readiness: can this instance serve requests? (resilience-lab RL-03)

        /health is liveness and stays 200 while the process runs. This checks
        the database too, so a load balancer can stop sending traffic while
        it's unreachable; the error handler above turns a failure into 503.
        """
        with engine.connect() as conn:
            conn.execute(text("SELECT 1"))
        return {"status": "ready"}

    @app.get("/metrics", include_in_schema=False)
    def metrics() -> Response:
        DEBUG_BUFFER_ENTRIES.set(len(debug_buffer))
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)
