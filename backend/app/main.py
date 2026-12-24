import json
import logging
import os
import time

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse
from fastapi.exceptions import RequestValidationError
from sqlalchemy import text

from app import __version__
from app.analytics import router as analytics_router
from app.auth import Db, router as auth_router
from app.finance_routes import router as finance_router
from app.invoice_routes import router as invoice_router
from app.salary_routes import router as salary_router
from app.shared_routes import router as shared_router

app = FastAPI(title="MyCoins API", version=__version__, docs_url=None, redoc_url=None, openapi_url=None)
log = logging.getLogger("uvicorn.error")
origins = set(os.getenv("MYCOINS_ALLOWED_ORIGINS",
    "https://localhost:8080,https://127.0.0.1:8080"
).split(","))


@app.exception_handler(RequestValidationError)
async def invalid_input(request: Request, exc: RequestValidationError):
    # Never echo submitted credentials or personal information.
    return JSONResponse({"detail": "Confira os dados informados."}, status_code=422)


@app.middleware("http")
async def protect_and_log(request: Request, call_next):
    started = time.monotonic()
    if request.url.path.startswith("/v1/") and request.method in {"POST", "PUT", "PATCH", "DELETE"}:
        origin = request.headers.get("origin")
        if request.headers.get("x-mycoins-request") != "1" or (origin and origin not in origins):
            return JSONResponse({"detail": "Origem da solicitação não autorizada"}, status_code=403)
        try:
            size = int(request.headers.get("content-length", "0"))
        except ValueError:
            return JSONResponse({"detail": "Tamanho inválido"}, status_code=400)
        if size > 6 * 1024 * 1024:
            return JSONResponse({"detail": "Arquivo muito grande"}, status_code=413)
    response = await call_next(request)
    response.headers["X-Content-Type-Options"] = "nosniff"
    response.headers["X-Frame-Options"] = "DENY"
    response.headers["Referrer-Policy"] = "same-origin"
    if request.url.path.startswith("/v1/"):
        response.headers["Cache-Control"] = "no-store"
    route = request.scope.get("route")
    log.info(json.dumps({"event": "request", "route": getattr(route, "path", "unmatched"),
                         "method": request.method, "status": response.status_code,
                         "duration_ms": round((time.monotonic() - started) * 1000)}))
    return response


@app.get("/health")
def health():
    return {"status": "ok", "version": __version__}


@app.get("/ready")
def ready(db: Db):
    from app.protection import fingerprint
    if db.get_bind().dialect.name == "postgresql":
        valid = db.scalar(text("""SELECT check_value = :v AND NOT rolsuper AND NOT rolbypassrls
            FROM key_check CROSS JOIN pg_roles WHERE rolname=current_user"""),
            {"v": fingerprint("database-v1")})
        if not valid:
            return JSONResponse({"status": "unavailable"}, status_code=503)
    return {"status": "ready"}


for router in (auth_router, finance_router, invoice_router, shared_router, salary_router, analytics_router):
    app.include_router(router)
