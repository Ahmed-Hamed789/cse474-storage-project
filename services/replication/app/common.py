import json
import os
import secrets
import time
import uuid
from collections.abc import Callable
from contextvars import ContextVar
from datetime import UTC, datetime

from fastapi import FastAPI, Header
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response
from prometheus_client import CONTENT_TYPE_LATEST, Counter, Histogram, generate_latest
from starlette.exceptions import HTTPException

request_id = ContextVar("request_id")
service_name = ContextVar("service")
labels = ["service", "method", "path"]
requests = Counter("http_requests_total", "Requests", labels + ["status"])
duration = Histogram("http_request_duration_seconds", "Request time", labels)


class ApiError(Exception):
    def __init__(self, status, code, message, details=None):
        self.status = status
        self.error = {"code": code, "message": message, "details": details or {}}


def ok(data: dict, status: int = 200):
    meta = {"service": service_name.get(), "request_id": request_id.get()}
    return JSONResponse({"success": True, "data": data, "meta": meta}, status)


def require_internal(token: str = Header("", alias="X-Internal-Token")):
    expected = os.getenv("INTERNAL_TOKEN")
    if not expected or not secrets.compare_digest(token.encode(), expected.encode()):
        raise ApiError(401, "UNAUTHORIZED", "Invalid internal token")


def call_headers():
    return {
        "X-Request-ID": request_id.get(),
        "X-Internal-Token": os.environ["INTERNAL_TOKEN"],
    }


def create_app(service: str, ready: Callable[[], None], lifespan=None):
    app = FastAPI(lifespan=lifespan, redoc_url=None)

    @app.exception_handler(ApiError)
    async def error(request, exc):
        meta = {"service": service, "request_id": request.state.request_id}
        return JSONResponse(
            {"success": False, "error": exc.error, "meta": meta}, exc.status
        )

    @app.exception_handler(RequestValidationError)
    async def validation(request, exc):
        return await error(
            request, ApiError(422, "VALIDATION_ERROR", "Invalid request")
        )

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        code = {404: "NOT_FOUND", 405: "METHOD_NOT_ALLOWED"}.get(
            exc.status_code, "HTTP_ERROR"
        )
        return await error(request, ApiError(exc.status_code, code, exc.detail))

    @app.middleware("http")
    async def observe(request, call_next):
        start = time.monotonic()
        rid = request.headers.get("X-Request-ID") or str(uuid.uuid4())
        request.state.request_id = rid
        request_id.set(rid)
        service_name.set(service)
        try:
            response = await call_next(request)
        except Exception:  # noqa: BLE001 - hide unexpected errors from clients
            response = await error(
                request, ApiError(500, "INTERNAL_ERROR", "Internal server error")
            )
        elapsed = time.monotonic() - start
        path = getattr(request.scope.get("route"), "path", "unmatched")
        status = response.status_code
        method = request.method
        requests.labels(service, method, path, status).inc()
        duration.labels(service, method, path).observe(elapsed)
        print(
            json.dumps(
                {
                    "time": datetime.now(UTC).isoformat(),
                    "level": "ERROR" if status >= 500 else "INFO",
                    "service": service,
                    "request_id": rid,
                    "method": method,
                    "path": path,
                    "status": status,
                    "duration_ms": round(elapsed * 1000, 3),
                }
            ),
            flush=True,
        )
        return response

    @app.get("/health")
    def health():
        return ok({"status": "healthy"})

    @app.get("/ready")
    def readiness():
        try:
            ready()
        except Exception:  # noqa: BLE001 - any failed probe means unavailable
            raise ApiError(503, "NOT_READY", "Database unavailable")
        return ok({"status": "ready"})

    @app.get("/metrics")
    def metrics():
        return Response(generate_latest(), media_type=CONTENT_TYPE_LATEST)

    return app
