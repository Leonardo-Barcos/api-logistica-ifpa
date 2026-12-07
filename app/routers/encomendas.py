"""Os 4 endpoints da ficha LogiCloud API, todos protegidos por X-API-Key."""
from typing import Annotated

from fastapi import APIRouter, Depends, Path, Request, Response, status

from ..database import EncomendaRepository
from ..erros import ErroAPI
from ..schemas import (AtualizarStatusDTO, CancelamentoDTO, CriarEncomendaDTO,
                       EncomendaDTO, ErroPadronizadoDTO, StatusEncomenda)
from ..security import cliente_autenticado
from ..services import calcular_frete, validar_transicao

ERRO = {"model": ErroPadronizadoDTO}

router = APIRouter(
    prefix="/api/v1/encomendas",
    tags=["Encomendas"],
    responses={401: {**ERRO, "description": "Credencial ausente ou inválida"}},
)

Cliente = Annotated[str, Depends(cliente_autenticado)]
IdEncomenda = Annotated[str, Path(examples=["3f2c9a1e-7b5d-4c1a-9e8f-2a6b4d0c1e77"])]
CodigoRastreio = Annotated[str, Path(examples=["LOG-889123"])]


def _repo(request: Request) -> EncomendaRepository:
    return request.app.state.repo


Repo = Annotated[EncomendaRepository, Depends(_repo)]


def _nao_encontrada(identificador: str) -> ErroAPI:
    # Encomenda de outro cliente recebe a mesma resposta de uma inexistente.
    # Um 403 confirmaria que o identificador existe e facilitaria a enumeração.
    return ErroAPI(404, "ENCOMENDA_NAO_ENCONTRADA",
                   f"Nenhuma encomenda encontrada para '{identificador}'.")


def _alterar_status(repo: EncomendaRepository, cliente: str, id_encomenda: str,
                    novo: StatusEncomenda, localizacao: str) -> None:
    encomenda = repo.buscar_por_id(cliente, id_encomenda)
    if encomenda is None:
        raise _nao_encontrada(id_encomenda)
    atual = StatusEncomenda(encomenda["status"])
    validar_transicao(atual, novo)
    if not repo.mudar_status(cliente, id_encomenda, atual, novo, localizacao):
        raise ErroAPI(409, "CONFLITO_DE_ATUALIZACAO",
                      "A encomenda foi alterada por outra requisição. Consulte e tente de novo.")


@router.post(
    "", response_model=EncomendaDTO, status_code=status.HTTP_201_CREATED,
    summary="Cadastrar nova encomenda",
    responses={400: {**ERRO, "description": "peso_kg <= 0, CEP ou modalidade inválidos"}},
)
def cadastrar_encomenda(dados: CriarEncomendaDTO, response: Response,
                        cliente: Cliente, repo: Repo):
    """Registra a encomenda com status REGISTRADO e calcula o frete:
    R$ 15,00 + R$ 5,00/kg (CONVENCIONAL) ou R$ 25,00 + R$ 10,00/kg (EXPRESSO)."""
    encomenda = repo.criar(cliente, dados, calcular_frete(dados.peso_kg, dados.modalidade))
    response.headers["Location"] = f"{router.prefix}/{encomenda['codigo_rastreio']}"
    return encomenda


@router.get(
    "/{codigo_rastreio}", response_model=EncomendaDTO,
    summary="Consultar rastreamento",
    responses={404: {**ERRO, "description": "Código de rastreio não encontrado"}},
)
def consultar_rastreamento(codigo_rastreio: CodigoRastreio, cliente: Cliente, repo: Repo):
    """Retorna a encomenda com o histórico completo de movimentações."""
    encomenda = repo.buscar_por_codigo(cliente, codigo_rastreio)
    if encomenda is None:
        raise _nao_encontrada(codigo_rastreio)
    return encomenda


@router.put(
    "/{id_encomenda}/status", response_model=EncomendaDTO,
    summary="Atualizar status/localização",
    responses={
        400: {**ERRO, "description": "Encomenda em status final ou transição fora do fluxo"},
        404: {**ERRO, "description": "id_encomenda inexistente"},
    },
)
def atualizar_status(id_encomenda: IdEncomenda, dados: AtualizarStatusDTO,
                     cliente: Cliente, repo: Repo):
    """Segue o fluxo REGISTRADO → EM_TRANSITO → SAIU_PARA_ENTREGA → ENTREGUE.
    Repetir o status atual registra só a nova localização."""
    _alterar_status(repo, cliente, id_encomenda, dados.novo_status, dados.localizacao_atual)
    return repo.buscar_por_id(cliente, id_encomenda)


@router.delete(
    "/{id_encomenda}", response_model=CancelamentoDTO,
    summary="Cancelar encomenda",
    responses={
        400: {**ERRO, "description": "Encomenda já ENTREGUE ou já CANCELADA"},
        404: {**ERRO, "description": "id_encomenda inexistente"},
    },
)
def cancelar_encomenda(id_encomenda: IdEncomenda, cliente: Cliente, repo: Repo):
    """Cancela a encomenda e mantém o registro, com o histórico, para auditoria."""
    _alterar_status(repo, cliente, id_encomenda, StatusEncomenda.CANCELADO,
                    "Cancelada pelo cliente")
    return {"mensagem": "Encomenda cancelada com sucesso.",
            "id_encomenda": id_encomenda, "status": StatusEncomenda.CANCELADO}
