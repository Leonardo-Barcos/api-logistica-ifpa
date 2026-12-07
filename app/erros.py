"""Erro de negócio com o formato padronizado exigido na ficha do domínio:

    {"codigo_erro": "...", "mensagem": "...", "timestamp": "2026-11-05T14:30:00Z"}
"""
from datetime import datetime, timezone

from fastapi.responses import JSONResponse


class ErroAPI(Exception):
    def __init__(self, status: int, codigo_erro: str, mensagem: str,
                 headers: dict | None = None):
        super().__init__(mensagem)
        self.status = status
        self.codigo_erro = codigo_erro
        self.mensagem = mensagem
        self.headers = headers


def resposta_erro(status: int, codigo_erro: str, mensagem: str,
                  headers: dict | None = None) -> JSONResponse:
    agora = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    return JSONResponse(
        status_code=status,
        content={"codigo_erro": codigo_erro, "mensagem": mensagem, "timestamp": agora},
        headers=headers,
    )
