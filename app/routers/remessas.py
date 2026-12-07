from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Path, Query, Request, Response, status

from ..repository import RemessaRepository
from ..schemas import ErroOut, EventoIn, RemessaIn, RemessaOut, StatusRemessa
from ..security import cliente_autenticado
from ..services import TransicaoInvalida, cotar_frete, validar_transicao

router = APIRouter(
    prefix="/api/v1/remessas",
    tags=["Remessas"],
    responses={
        401: {"model": ErroOut, "description": "Credencial ausente ou inválida"},
        422: {"model": ErroOut, "description": "Corpo ou parâmetros inválidos"},
    },
)

NAO_ENCONTRADA = {404: {"model": ErroOut, "description": "Remessa não encontrada"}}
CONFLITO = {409: {"model": ErroOut, "description": "Operação incompatível com o status atual"}}

Codigo = Annotated[str, Path(pattern=r"^LG[A-Z2-9]{10}$", examples=["LG7KQ2MXP9TB"])]
Cliente = Annotated[str, Depends(cliente_autenticado)]


def _repo(request: Request) -> RemessaRepository:
    return request.app.state.repo


Repo = Annotated[RemessaRepository, Depends(_repo)]


def _buscar_ou_404(repo: RemessaRepository, cliente: str, codigo: str) -> dict:
    # Uma remessa de outro cliente recebe a mesma resposta de uma inexistente.
    # Responder 403 confirmaria que o código existe e facilitaria a enumeração.
    remessa = repo.buscar(cliente, codigo)
    if remessa is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"Remessa {codigo} não encontrada.")
    return remessa


@router.post("", response_model=RemessaOut, status_code=status.HTTP_201_CREATED,
             summary="Registra uma remessa e calcula o frete")
def criar_remessa(dados: RemessaIn, response: Response, cliente: Cliente, repo: Repo):
    remessa = repo.criar(cliente, dados, cotar_frete(dados))
    response.headers["Location"] = f"{router.prefix}/{remessa['codigo']}"
    return remessa


@router.get("", response_model=list[RemessaOut],
            summary="Lista as remessas do cliente autenticado")
def listar_remessas(
    cliente: Cliente,
    repo: Repo,
    status_filtro: Annotated[StatusRemessa | None, Query(alias="status")] = None,
    limite: Annotated[int, Query(ge=1, le=100)] = 20,
    deslocamento: Annotated[int, Query(ge=0)] = 0,
):
    return repo.listar(cliente, status_filtro, limite, deslocamento)


@router.get("/{codigo}", response_model=RemessaOut, responses=NAO_ENCONTRADA,
            summary="Consulta uma remessa e seu histórico de rastreio")
def obter_remessa(codigo: Codigo, cliente: Cliente, repo: Repo):
    return _buscar_ou_404(repo, cliente, codigo)


@router.put("/{codigo}", response_model=RemessaOut, responses={**NAO_ENCONTRADA, **CONFLITO},
            summary="Altera os dados de uma remessa que ainda não foi coletada")
def atualizar_remessa(codigo: Codigo, dados: RemessaIn, cliente: Cliente, repo: Repo):
    remessa = _buscar_ou_404(repo, cliente, codigo)
    if remessa["status"] != StatusRemessa.CRIADA.value or not repo.atualizar_dados(
        cliente, codigo, dados, cotar_frete(dados)
    ):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            f"A remessa está em {remessa['status']}; só é possível alterar remessas em CRIADA.",
        )
    return repo.buscar(cliente, codigo)


@router.delete("/{codigo}", status_code=status.HTTP_204_NO_CONTENT,
               responses={**NAO_ENCONTRADA, **CONFLITO},
               summary="Cancela uma remessa que ainda não foi coletada")
def cancelar_remessa(codigo: Codigo, cliente: Cliente, repo: Repo):
    # O registro é mantido com status CANCELADA para preservar o histórico.
    _mudar_status(repo, cliente, codigo, StatusRemessa.CANCELADA,
                  "Sistema", "Cancelada pelo cliente")
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.post("/{codigo}/eventos", response_model=RemessaOut,
             status_code=status.HTTP_201_CREATED, responses={**NAO_ENCONTRADA, **CONFLITO},
             summary="Registra um evento de rastreio e avança o status")
def registrar_evento(codigo: Codigo, evento: EventoIn, cliente: Cliente, repo: Repo):
    _mudar_status(repo, cliente, codigo, evento.status, evento.local, evento.observacao)
    return repo.buscar(cliente, codigo)


def _mudar_status(repo: RemessaRepository, cliente: str, codigo: str,
                  novo: StatusRemessa, local: str, observacao: str | None) -> None:
    atual = StatusRemessa(_buscar_ou_404(repo, cliente, codigo)["status"])
    try:
        validar_transicao(atual, novo)
    except TransicaoInvalida as erro:
        raise HTTPException(status.HTTP_409_CONFLICT, str(erro)) from None
    if not repo.registrar_evento(cliente, codigo, atual, novo, local, observacao):
        raise HTTPException(
            status.HTTP_409_CONFLICT,
            "A remessa foi alterada por outra requisição. Consulte e tente de novo.",
        )
