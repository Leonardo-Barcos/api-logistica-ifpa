import logging
from datetime import datetime, timezone
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import RedirectResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from .config import Settings, carregar_settings
from .database import EncomendaRepository
from .erros import ErroAPI, resposta_erro
from .routers import encomendas

VERSAO = "2.0.0"
log = logging.getLogger("logicloud")

DESCRICAO = """
**LogiCloud API**: gestão de encomendas da LogiCloud Express na Região
Metropolitana de Belém. Cadastro com cálculo de frete, rastreamento por código,
atualização de status/localização e cancelamento.

**Autenticação:** todas as rotas de `/api/v1/encomendas` exigem o cabeçalho
`X-API-Key`. Cada chave pertence a um cliente, e cada cliente só enxerga as
próprias encomendas. Use o botão **Authorize** para testar por aqui.
"""

MENSAGENS_VALIDACAO = {
    "missing": "campo obrigatório",
    "extra_forbidden": "campo não faz parte do contrato",
    "greater_than": "deve ser maior que {gt:g}",
    "less_than_equal": "deve ser no máximo {le:g}",
    "string_pattern_mismatch": "formato inválido",
    "string_too_short": "texto curto demais (mínimo {min_length} caracteres)",
    "string_too_long": "texto longo demais (máximo {max_length} caracteres)",
    "enum": "valor inválido; use um de: {expected}",
    "float_parsing": "deve ser um número",
    "json_invalid": "JSON malformado",
    "model_attributes_type": "o corpo deve ser um objeto JSON",
}


def _traduzir(erro: dict) -> str:
    campo = ".".join(str(p) for p in erro["loc"] if p != "body") or "corpo"
    if erro["type"] == "json_invalid":
        campo = "corpo"
    modelo = MENSAGENS_VALIDACAO.get(erro["type"])
    try:
        texto = modelo.format(**erro.get("ctx", {})) if modelo else erro["msg"]
    except KeyError:
        texto = erro["msg"]
    return f"{campo}: {texto.replace(' or ', ' ou ')}"


CODIGOS_HTTP = {
    404: "RECURSO_NAO_ENCONTRADO",
    405: "METODO_NAO_PERMITIDO",
}


def create_app(settings: Settings | None = None) -> FastAPI:
    settings = settings or carregar_settings()

    app = FastAPI(
        title="LogiCloud API",
        version=VERSAO,
        description=DESCRICAO,
        contact={"name": "Leonardo Barcos e Lucas Lobato"},
    )
    app.state.settings = settings
    app.state.repo = EncomendaRepository(settings.caminho_banco)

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

    @app.exception_handler(ErroAPI)
    async def tratar_erro_api(_: Request, exc: ErroAPI):
        return resposta_erro(exc.status, exc.codigo_erro, exc.mensagem, exc.headers)

    @app.exception_handler(RequestValidationError)
    async def tratar_validacao(_: Request, exc: RequestValidationError):
        # A ficha pede 400 Bad Request para dados inválidos (o padrão do
        # FastAPI seria 422).
        problemas = "; ".join(_traduzir(e) for e in exc.errors())
        return resposta_erro(400, "DADOS_INVALIDOS", f"Requisição inválida. {problemas}")

    @app.exception_handler(StarletteHTTPException)
    async def tratar_http(_: Request, exc: StarletteHTTPException):
        codigo = CODIGOS_HTTP.get(exc.status_code, HTTPStatus(exc.status_code).name)
        mensagem = exc.detail if isinstance(exc.detail, str) else HTTPStatus(exc.status_code).phrase
        return resposta_erro(exc.status_code, codigo, mensagem, getattr(exc, "headers", None))

    @app.exception_handler(Exception)
    async def tratar_inesperado(_: Request, exc: Exception):
        # Nunca devolve stack trace ao cliente; o detalhe fica só no log.
        log.exception("Erro não tratado", exc_info=exc)
        return resposta_erro(500, "ERRO_INTERNO", "Erro interno no servidor.")

    @app.get("/", include_in_schema=False)
    def raiz():
        return RedirectResponse("/docs")

    @app.get("/api/v1/health", tags=["Infraestrutura"], summary="Verificação de saúde (pública)")
    def health():
        return {
            "status": "ONLINE",
            "servico": "logicloud-api",
            "versao": VERSAO,
            "horario_utc": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        }

    app.include_router(encomendas.router)
    return app


app = create_app()
