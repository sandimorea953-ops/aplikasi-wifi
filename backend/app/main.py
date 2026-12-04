from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.routes import router
from app.core.config import Settings, get_settings
from app.api.orders import router as orders_router
from app.db.session import configure_database
from app.api.payments import router as payments_router
from app.api.doku import router as doku_router
from app.api.ruijie_mock import router as ruijie_router
from app.api.admin import router as admin_router
from app.core.admin_auth import AdminAuthLimiter
from app.core.api_security import OriginBoundaryMiddleware
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.middleware.cors import CORSMiddleware
from urllib.parse import urlsplit


def create_app(settings: Settings | None = None) -> FastAPI:
    import logging
    import os
    config = settings if settings is not None else get_settings()
    startup_logger = logging.getLogger("biconnect.startup")

    @asynccontextmanager
    async def lifespan(application):
        if config.environment == "production":
            ok, issues = config.validate_production_readiness()
            if not ok:
                startup_logger.warning("Production readiness issues detected: %s", "; ".join(issues))
            else:
                startup_logger.info("BiConnect production configuration readiness checks PASSED.")
        embedded_worker = os.getenv("BICONNECT_EMBEDDED_WORKER", "true").lower() == "true"
        if config.environment != "test" and embedded_worker:
            try:
                from app.services.reminder_service import ReminderSchedulerWorker
                worker = ReminderSchedulerWorker.get_instance()
                worker.start(interval_seconds=60)
                application.state.reminder_worker = worker
            except Exception as exc:
                startup_logger.warning("Embedded reminder worker failed to start cleanly: %s", type(exc).__name__)
        if config.baileys_bot_catalog_enabled:
            try:
                from pathlib import Path
                from app.domain.customer_store import CustomerDataStore
                from app.services.baileys_catalog_lifecycle import BaileysCatalogLifecycleManager
                mgr = BaileysCatalogLifecycleManager(
                    settings=config,
                    store=CustomerDataStore(db_path=getattr(config, "vault_db_path", None)),
                    repo_root=Path(__file__).resolve().parents[2],
                )
                application.state.baileys_lifecycle = mgr
                mgr.recover_on_restart()
            except Exception as exc:
                startup_logger.warning("Baileys catalog restart recovery skipped: %s", type(exc).__name__)
        yield
        if config.environment != "test":
            worker = getattr(application.state, "reminder_worker", None)
            if worker:
                worker.stop()
        engine = getattr(application.state, "db_engine", None)
        if engine is not None:
            engine.dispose()

    is_prod = config.environment == "production"
    docs_path = None if is_prod else "/docs"
    redoc_path = None if is_prod else "/redoc"
    openapi_path = None if is_prod else "/openapi.json"
    app_desc = "BiConnect API" if is_prod else "Order API. Midtrans: /payments/docs. DOKU simulator: /doku/docs. Ruijie mock: /ruijie/docs"
    application = FastAPI(title=config.app_name, version="0.3.0", docs_url=docs_path, redoc_url=redoc_path, openapi_url=openapi_path, lifespan=lifespan,
                          description=app_desc)
    application.state.settings = config
    configure_database(application, config)
    application.include_router(router)
    application.include_router(orders_router)
    from app.api.customer_checkout import router as customer_checkout_router
    application.include_router(customer_checkout_router, include_in_schema=False)
    payments = FastAPI(title="BiConnect QRIS Sandbox", version="0.3.0", docs_url=docs_path, redoc_url=redoc_path, openapi_url=openapi_path)
    payments.state = application.state
    payments.include_router(payments_router)
    application.mount("/payments", payments)
    doku = FastAPI(title="BiConnect DOKU local simulator and Sandbox foundations", version="0.1.0", docs_url=docs_path, redoc_url=redoc_path, openapi_url=openapi_path)
    doku.state = application.state
    doku.include_router(doku_router)
    from app.api.doku_webhook import router as doku_webhook_router
    doku.include_router(doku_webhook_router)
    application.include_router(doku_webhook_router, include_in_schema=False)
    from app.api.mayar_webhook import router as mayar_webhook_router
    application.include_router(mayar_webhook_router, include_in_schema=False)
    application.mount("/doku", doku)
    ruijie = FastAPI(title="BiConnect Ruijie mock vouchers - no active hotspot access", version="0.1.0", docs_url=docs_path, redoc_url=redoc_path, openapi_url=openapi_path)
    ruijie.state = application.state
    ruijie.include_router(ruijie_router)
    application.mount("/ruijie", ruijie)
    admin = FastAPI(title="BiConnect private read-only admin", docs_url=None, redoc_url=None, openapi_url=None)
    admin.state = application.state
    admin.state.admin_auth_limiter = AdminAuthLimiter()
    origins = config.admin_allowed_origins
    for origin in origins:
        parsed = urlsplit(origin)
        if (parsed.scheme not in ("http", "https") or not parsed.netloc or parsed.username or parsed.password
                or parsed.path not in ("", "/") or parsed.query or parsed.fragment or "*" in origin):
            raise ValueError("Admin CORS origins must be explicit HTTP(S) origins")
    if origins:
        admin.add_middleware(CORSMiddleware, allow_origins=origins, allow_methods=["GET"], allow_headers=["Authorization"], allow_credentials=False)

    @admin.middleware("http")
    async def admin_headers(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        response.headers["Pragma"] = "no-cache"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @admin.exception_handler(RequestValidationError)
    async def admin_validation_error(request, error):
        return JSONResponse(status_code=422, content={"detail": "Invalid admin filter or pagination"})

    admin.include_router(admin_router)
    from app.api.voucher_operations import admin_router as operations_admin_router
    admin.include_router(operations_admin_router)
    from app.api.m7 import admin_router as m7_admin_router,router as m7_router
    admin.include_router(m7_admin_router)
    from app.api.mac_requests import admin_router as mac_admin_router, router as mac_router
    admin.include_router(mac_admin_router)
    from app.api.communications import router as communications_router
    admin.include_router(communications_router)
    from app.api.interactive_admin import router as interactive_admin_router
    admin.include_router(interactive_admin_router)
    from app.api.network_controller import admin_router as network_controller_admin_router, ingest_router as network_controller_ingest_router
    admin.include_router(network_controller_admin_router)
    application.include_router(network_controller_ingest_router, include_in_schema=False)
    application.mount("/admin", admin)
    from app.api.bot import router as bot_router
    bot_app = FastAPI(title="BiConnect local bot simulator",docs_url=None,redoc_url=None,openapi_url=None)
    bot_app.state=application.state
    bot_app.state.bot_auth_limiter=AdminAuthLimiter()
    bot_app.include_router(bot_router)
    from app.api.interactive import router as interactive_router
    bot_app.include_router(interactive_router)
    from app.api.session_recovery import router as recovery_router
    bot_app.include_router(recovery_router)
    bot_app.include_router(mac_router)
    from app.api.bridge import router as bridge_router
    bot_app.include_router(bridge_router)
    from app.api.voucher_purchase import router as voucher_purchase_router
    bot_app.include_router(voucher_purchase_router)
    from app.api.voucher_operations import router as operations_router
    bot_app.include_router(operations_router)
    from app.api.meta_fake import router as meta_fake_router
    bot_app.include_router(meta_fake_router)
    bot_app.include_router(m7_router)
    from app.api.runtime import router as runtime_router
    bot_app.include_router(runtime_router)
    from app.api.meta_webhook import router as meta_webhook_router
    application.include_router(meta_webhook_router)
    bot_app.include_router(meta_webhook_router)
    from app.api.api_co_id_webhook import router as api_co_id_webhook_router
    application.include_router(api_co_id_webhook_router)
    bot_app.include_router(api_co_id_webhook_router)
    from app.api.direct_adapter_webhook import router as direct_adapter_webhook_router
    application.include_router(direct_adapter_webhook_router)
    from app.api.whatsapp_health import router as whatsapp_health_router
    application.include_router(whatsapp_health_router)
    if config.environment != "production":
        from app.api.staging_webhook import router as staging_webhook_router
        application.include_router(staging_webhook_router, include_in_schema=False)
    bot_app.middleware("http")(admin_headers)
    bot_app.exception_handler(RequestValidationError)(admin_validation_error)
    application.mount("/bot",bot_app)
    application.add_middleware(OriginBoundaryMiddleware, environment=config.environment)
    return application


app = create_app()
