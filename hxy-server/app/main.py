import asyncio
from contextlib import asynccontextmanager, suppress

from fastapi import FastAPI

from app.api import admin, admin_catalog, admin_v2, auth, catalog, coupons, health, integrations, occupancies, operations, orders, payments, selections, share, technician, technician_admin, tracking, media, visit_feedback, wechat_official
from app.core.config import settings
from app.api import daily_learning, learning_cycle, learning_tryouts, tcm_reports, staff_workbench, personal_training, technician_service_feedback, member_followups
from app.api import manager_supply, manager_today, store_inventory, manager_purchase, store_returns, manager_records
from app.api import technician_customers, wecom_staff, staff_learning, manager_coupons, manager_daily
from app.core.staff_access import bind_staff_request_scope, reset_staff_request_scope
from app.openapi import install_admin_catalog_openapi
from app.release_static import mount_release_static_files
from app.services.occupancy_scheduler import start_occupancy_scheduler, stop_occupancy_scheduler
from app.services.service_anomaly_scheduler import start_service_anomaly_scheduler, stop_service_anomaly_scheduler
from app.services.daily_learning import run_worker as schedule_daily_learning
from app.services.workbench_notifications import enabled as workbench_notifications_enabled, run_worker as deliver_workbench_notices
from app.services.inspection_reviews import run_worker as inspect_photos
from app.services.inspection_dispatch import enabled as inspection_dispatch_enabled, run_dispatcher
from app.services.daily_ops_retention import run_meeting_retention
from app.services.meeting_sessions import run_meeting_recovery


@asynccontextmanager
async def lifespan(_: FastAPI):
    start_occupancy_scheduler()
    start_service_anomaly_scheduler()
    inspection_worker = asyncio.create_task(inspect_photos()) if settings.inspection_ai_ready else None
    delivery_worker = asyncio.create_task(run_dispatcher()) if inspection_dispatch_enabled() else None
    stop_notices = asyncio.Event()
    meeting_retention = asyncio.create_task(run_meeting_retention(stop_notices))
    meeting_recovery = asyncio.create_task(run_meeting_recovery(stop_notices))
    learning_worker = (asyncio.create_task(schedule_daily_learning(stop_notices))
                       if settings.staff_learning_enabled and settings.technician_training_stores else None)
    notice_worker = asyncio.create_task(deliver_workbench_notices(stop_notices)) if workbench_notifications_enabled() else None
    try:
        yield
    finally:
        stop_notices.set()
        await meeting_retention
        await meeting_recovery
        if learning_worker is not None:
            await learning_worker
        if notice_worker is not None:
            await notice_worker
        if delivery_worker is not None:
            delivery_worker.cancel()
            with suppress(asyncio.CancelledError):
                await delivery_worker
        if inspection_worker is not None:
            inspection_worker.cancel()
            with suppress(asyncio.CancelledError):
                await inspection_worker
        stop_service_anomaly_scheduler()
        stop_occupancy_scheduler()

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="荷小悦顾客端 API（FastAPI + PostgreSQL）",
    openapi_url="/api/v1/openapi.json",
    docs_url="/api/v1/docs",
    redoc_url=None,
    lifespan=lifespan,
)


@app.middleware("http")
async def add_browser_security_headers(request, call_next):
    """Apply one conservative browser-security baseline to every public surface."""
    response = await call_next(request)
    response.headers.setdefault("X-Content-Type-Options", "nosniff")
    response.headers.setdefault("Referrer-Policy", "strict-origin-when-cross-origin")
    response.headers.setdefault("X-Frame-Options", "SAMEORIGIN")
    response.headers.setdefault(
        "Content-Security-Policy",
        "default-src 'self'; base-uri 'self'; object-src 'none'; frame-ancestors 'self'; "
        "script-src 'self' https://res.wx.qq.com; style-src 'self' 'unsafe-inline'; img-src 'self' data: https:; "
        "font-src 'self' data:; connect-src 'self'; form-action 'self'",
    )
    if request.url.path.startswith("/api/v1/"):
        response.headers.setdefault("Cache-Control", "no-store")
    if settings.environment == "production":
        response.headers.setdefault("Strict-Transport-Security", "max-age=31536000; includeSubDomains")
    return response


@app.middleware("http")
async def bind_request_scope(request, call_next):
    scope_token = bind_staff_request_scope(request.method, request.url.path)
    try:
        return await call_next(request)
    finally:
        reset_staff_request_scope(scope_token)

app.include_router(health.router, prefix="/api/v1")
app.include_router(staff_workbench.router, prefix="/api/v1")
app.include_router(personal_training.router, prefix="/api/v1")
app.include_router(technician_service_feedback.router, prefix="/api/v1")
app.include_router(member_followups.manager_router, prefix="/api/v1")
app.include_router(member_followups.technician_router, prefix="/api/v1")
app.include_router(auth.router, prefix="/api/v1")
app.include_router(tcm_reports.router, prefix="/api/v1")
app.include_router(integrations.router, prefix="/api/v1")
app.include_router(catalog.router, prefix="/api/v1")
app.include_router(orders.router, prefix="/api/v1")
app.include_router(payments.router, prefix="/api/v1")
app.include_router(coupons.router, prefix="/api/v1")
app.include_router(admin.router, prefix="/api/v1")
app.include_router(tracking.router, prefix="/api/v1")
app.include_router(admin_v2.router, prefix="/api/v1")
app.include_router(media.router, prefix="/api/v1")
app.include_router(admin_catalog.router, prefix="/api/v1")
app.include_router(operations.router, prefix="/api/v1")
app.include_router(selections.router, prefix="/api/v1")
app.include_router(visit_feedback.router, prefix="/api/v1")
app.include_router(occupancies.router, prefix="/api/v1")
app.include_router(technician.router, prefix="/api/v1")
app.include_router(technician_customers.router, prefix="/api/v1")
app.include_router(wecom_staff.router, prefix="/api/v1")
app.include_router(staff_learning.router, prefix="/api/v1")
app.include_router(daily_learning.router, prefix="/api/v1")
app.include_router(learning_cycle.router, prefix="/api/v1")
app.include_router(learning_tryouts.router, prefix="/api/v1")
app.include_router(manager_coupons.router, prefix="/api/v1")
app.include_router(manager_daily.router, prefix="/api/v1")
app.include_router(manager_daily.hq_router, prefix="/api/v1")
app.include_router(manager_supply.router, prefix="/api/v1")
app.include_router(store_inventory.router, prefix="/api/v1")
app.include_router(manager_purchase.router, prefix="/api/v1")
app.include_router(store_returns.router, prefix="/api/v1")
app.include_router(manager_today.router, prefix="/api/v1")
app.include_router(manager_records.router, prefix="/api/v1")
app.include_router(technician_admin.router, prefix="/api/v1")
app.include_router(share.router)
app.include_router(wechat_official.router)
mount_release_static_files(app)
install_admin_catalog_openapi(app)
