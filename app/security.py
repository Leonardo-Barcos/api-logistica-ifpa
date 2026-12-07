"""Autenticação stateless por API Key (cabeçalho X-API-Key).

Cada chave pertence a um cliente (embarcador). A dependência devolve o
identificador desse cliente, que as rotas usam para filtrar os dados: é isso
que impede um cliente autenticado de ler remessas de outro (BOLA).
"""
import hmac

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import APIKeyHeader

esquema_api_key = APIKeyHeader(
    name="X-API-Key",
    auto_error=False,
    description="Chave de acesso do cliente, enviada em toda requisição protegida.",
)


def _nao_autorizado(detalhe: str) -> HTTPException:
    return HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail=detalhe,
        headers={"WWW-Authenticate": 'ApiKey header="X-API-Key"'},
    )


def cliente_autenticado(
    request: Request, chave: str | None = Depends(esquema_api_key)
) -> str:
    if not chave:
        raise _nao_autorizado("Cabeçalho 'X-API-Key' ausente.")

    # compare_digest leva o mesmo tempo para qualquer entrada, o que evita
    # descobrir a chave caractere por caractere medindo o tempo de resposta.
    recebida = chave.encode()
    for chave_valida, cliente in request.app.state.settings.chaves_api.items():
        if hmac.compare_digest(recebida, chave_valida.encode()):
            return cliente

    raise _nao_autorizado("Chave de API inválida.")
