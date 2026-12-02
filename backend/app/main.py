import logging
from contextlib import asynccontextmanager
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.middleware.cors import CORSMiddleware

from app.api.router import api_router
from app.config import settings
from app.database import async_session_maker
from app.services.auth_service import create_default_admin
from app.services.seed_service import seed_initial_data
from app.collectors.scheduler import start_scheduler, stop_scheduler
from app.notifications.websocket import manager

logging.basicConfig(level=logging.INFO)
logging.getLogger("httpx").setLevel(logging.WARNING)
logging.getLogger("httpcore").setLevel(logging.WARNING)
logger = logging.getLogger("nova.main")

@asynccontextmanager
async def lifespan(app: FastAPI):
    from app.core.crypto import validate_production_secrets, migrate_device_credentials
    validate_production_secrets()

    async with async_session_maker() as db:
        await create_default_admin(db)
        await seed_initial_data(db)

        try:
            await migrate_device_credentials(db)
        except Exception as mig_err:
            logger.warning(f"Credential migration skipped: {mig_err}")

    try:
        await start_scheduler()
    except Exception as e:
        logger.warning(f"Scheduler could not start: {e}")

    try:
        from app.services.syslog_service import start_syslog_server, cleanup_old_syslogs
        await start_syslog_server()
        await cleanup_old_syslogs(retention_days=7)
    except Exception as e:
        logger.warning(f"Syslog receiver could not start: {e}")

    try:
        from app.services.flow.flow_service import start_flow_receiver
        await start_flow_receiver()
    except Exception as e:
        logger.warning(f"NetFlow receiver could not start: {e}")

    try:
        from app.notifications.telegram_worker import start_telegram_worker
        await start_telegram_worker()
    except Exception as e:
        logger.warning(f"Telegram worker could not start: {e}")

    yield

    try:
        from app.services.flow.flow_service import stop_flow_receiver
        stop_flow_receiver()
    except Exception as e:
        logger.warning(f"Error stopping NetFlow receiver: {e}")

    try:
        from app.services.syslog_service import stop_syslog_server
        stop_syslog_server()
    except Exception as e:
        logger.warning(f"Error stopping Syslog server: {e}")

    try:
        from app.notifications.telegram_worker import stop_telegram_worker
        await stop_telegram_worker()
    except Exception as e:
        logger.warning(f"Error stopping Telegram worker: {e}")

    try:
        stop_scheduler()
    except Exception as e:
        logger.warning(f"Error stopping scheduler: {e}")

app = FastAPI(
    title="NOVA: Network Operations & Vision Analytics",
    description="Sistem Network Operations Center untuk monitoring dan telemetri jaringan real-time",
    version="1.0.0",
    docs_url="/docs" if settings.DEBUG else None,
    redoc_url="/redoc" if settings.DEBUG else None,
    lifespan=lifespan
)

cors_origins = settings.allowed_origins_list
app.add_middleware(
    CORSMiddleware,
    allow_origins=cors_origins,
    allow_credentials="*" not in cors_origins,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["Authorization", "Content-Type", "Accept"],
)

app.include_router(api_router, prefix="/api")

@app.get("/api/health")
@app.get("/health")
async def health_check():
    return {
        "status": "ok",
        "app": settings.APP_NAME,
        "version": "1.0.0"
    }

@app.websocket("/ws")
async def websocket_endpoint(websocket: WebSocket):
    token = websocket.query_params.get("token")
    if not token:
        await websocket.close(code=1008, reason="Missing authentication token")
        return

    from app.core.security import decode_access_token
    payload = decode_access_token(token)
    if not payload or not payload.get("sub"):
        await websocket.close(code=1008, reason="Invalid or expired token")
        return

    await manager.connect(websocket)
    try:
        while True:
            data = await websocket.receive_text()
            if data == "ping":
                await websocket.send_text("pong")
    except WebSocketDisconnect:
        manager.disconnect(websocket)
    except Exception:
        manager.disconnect(websocket)
