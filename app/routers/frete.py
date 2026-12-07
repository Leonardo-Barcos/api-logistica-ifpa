from typing import Annotated

from fastapi import APIRouter, Depends

from ..schemas import CotacaoFreteIn, CotacaoFreteOut, ErroOut
from ..security import cliente_autenticado
from ..services import cotar_frete

router = APIRouter(prefix="/api/v1/frete", tags=["Frete"])


@router.post(
    "/cotacao",
    response_model=CotacaoFreteOut,
    summary="Simula o frete sem registrar remessa",
    responses={401: {"model": ErroOut}, 422: {"model": ErroOut}},
)
def cotar(dados: CotacaoFreteIn, _cliente: Annotated[str, Depends(cliente_autenticado)]):
    return cotar_frete(dados)
