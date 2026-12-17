import threading

from fastapi import APIRouter, FastAPI, Request
from fastapi.encoders import jsonable_encoder
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from app.api import audit, auth, chat, documents, health, links, monitoring, sso, stats, support, users
from app.core.errors import validation_message

app = FastAPI(title="AI Knowledge Management System", docs_url="/api/docs", openapi_url="/api/openapi.json")

api = APIRouter(prefix="/api")
api.include_router(health.router)
api.include_router(auth.router)
api.include_router(sso.router)
api.include_router(chat.router)
api.include_router(support.router)
api.include_router(support.admin_router)
api.include_router(audit.router)
api.include_router(stats.router)
api.include_router(documents.router)
api.include_router(links.router)
api.include_router(links.admin_router)
api.include_router(users.router)
api.include_router(monitoring.router)
app.include_router(api)


@app.exception_handler(RequestValidationError)
async def _readable_validation_error(request: Request, exc: RequestValidationError) -> JSONResponse:
    # "detail" berupa kalimat yang bisa langsung ditampilkan antarmuka; rincian teknisnya tetap di "errors".
    errors = exc.errors()
    return JSONResponse(
        status_code=422,
        content={"detail": validation_message(list(errors)), "errors": jsonable_encoder(errors)},
    )


@app.on_event("startup")
def _warm_up_llm() -> None:
    # Di thread terpisah: memuat model bisa +-2 menit dan tidak boleh menahan health check.
    threading.Thread(target=chat.warm_up_model, daemon=True).start()
