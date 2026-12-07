"""Autenticação stateless por API Key (cabeçalho X-API-Key).

Cada chave pertence a um cliente (embarcador). A dependência devolve o
identificador desse cliente, que as rotas usam para filtrar os dados: é isso
que impede um cliente autenticado de ler ou alterar encomendas de outro (BOLA).
"""
import hmac

from fastapi import Depends, Request
from fastapi.security import APIKeyHeader

from .erros import ErroAPI

esquema_api_key = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    description="Chave de acesso do cliente, enviada em toda requisição protegida.",
)

CABECALHO_401 = {"WWW-Authenticate": 'ApiKey header="X-API-Key"'}


def cliente_autenticado(
    request: Request, chave: str | None = Depends(esquema_api_key)
) -> str:
    if not chave:
        raise ErroAPI(401, "NAO_AUTORIZADO", "Cabeçalho 'X-API-Key' ausente.", CABECALHO_401)

    # compare_digest leva o mesmo tempo para qualquer entrada, o que evita
    # descobrir a chave caractere por caractere medindo o tempo de resposta.
    recebida = chave.encode()
    for chave_valida, cliente in request.app.state.settings.chaves_api.items():
        if hmac.compare_digest(recebida, chave_valida.encode()):
            return cliente

    raise ErroAPI(401, "NAO_AUTORIZADO", "Chave de API inválida.", CABECALHO_401)
