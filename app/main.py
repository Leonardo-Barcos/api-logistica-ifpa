from datetime import datetime, timezone
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse, RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import Settings, carregar_settings
from .repository import RemessaRepository
from .routers import frete, remessas

VERSAO = "2.0.0"

DESCRICAO = """
API de gestão de remessas para o domínio de **Logística**: cotação de frete,
registro de remessas e rastreio por eventos.

**Autenticação:** as rotas em `/api/v1/remessas` e `/api/v1/frete` exigem o
cabeçalho `X-API-Key`. Cada chave pertence a um cliente, e cada cliente só
enxerga as próprias remessas. Use o botão **Authorize** para testar por aqui.
"""


def _erro(codigo: int, detalhe, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(
        status_code=codigo,
        content={"status": codigo, "erro": HTTPStatus(codigo).phrase, "detalhe": detalhe},
        headers=headers,
    )


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or carregar_settings()

    app = FastAPI(
        title="API Logística IFPA",
        version=VERSAO,
        description=DESCRICAO,
        contact={"name": "Leonardo Barcos e Lucas Lobato"},
    )
    app.state.settings = settings
    app.state.repo = RemessaRepository(settings.caminho_banco)

    # Autenticação é feita por cabeçalho, sem cookies; por isso
    # allow_credentials fica desligado, o que também torna seguro o uso de "*".
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.origens_cors,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "Authorization", "X-API-Key"],
        expose_headers=["Location"],
        max_age=3600,
    )

    @app.middleware("http")
    async def cabecalhos_de_seguranca(request: Request, call_next):
        resposta = await call_next(request)
        resposta.headers.setdefault("X-Content-Type-Options", "nosniff")
        resposta.headers.setdefault("X-Frame-Options", "DENY")
        resposta.headers.setdefault("Referrer-Policy", "no-referrer")
        if request.url.path.startswith("/api/"):
            resposta.headers.setdefault("Cache-Control", "no-store")
        return resposta

    @app.exception_handler(StarletteHTTPException)
    async def tratar_http(_: Request, exc: StarletteHTTPException):
        return _erro(exc.status_code, exc.detail, getattr(exc, "headers", None))

    @app.exception_handler(RequestValidationError)
    async def tratar_validacao(_: Request, exc: RequestValidationError):
        campos = [
            {"campo": ".".join(str(p) for p in e["loc"]), "mensagem": e["msg"]}
            for e in exc.errors()
        ]
        return _erro(422, campos)

    @app.get("/", include_in_schema=False)
    def raiz():
        return RedirectResponse("/docs")

    @app.get("/api/v1/health", tags=["Infraestrutura"], summary="Verificação de saúde (pública)")
    def health():
        return {
            "status": "ONLINE",
            "servico": "api-logistica-ifpa",
            "versao": VERSAO,
            "horario_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        }

    app.include_router(frete.router)
    app.include_router(remessas.router)
    return app


app = create_app()
