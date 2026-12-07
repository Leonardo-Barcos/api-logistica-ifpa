"""DTOs da LogiCloud API (ficha do Domínio 1: Logística & Frotas).

Os DTOs de entrada usam extra="forbid": um campo fora do contrato (por
exemplo "cliente_id" ou "status") é recusado com 400 em vez de ser aceito em
silêncio. Assim o cliente não consegue se declarar dono de outra encomenda
nem pular etapas do fluxo (mass assignment).
"""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


class Modalidade(str, Enum):
    CONVENCIONAL = "CONVENCIONAL"
    EXPRESSO = "EXPRESSO"


class StatusEncomenda(str, Enum):
    REGISTRADO = "REGISTRADO"
    EM_TRANSITO = "EM_TRANSITO"
    SAIU_PARA_ENTREGA = "SAIU_PARA_ENTREGA"
    ENTREGUE = "ENTREGUE"
    CANCELADO = "CANCELADO"


class _Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class CriarEncomendaDTO(_Entrada):
    destinatario_nome: str = Field(min_length=3, max_length=120, examples=["Maria Souza"])
    cep_destino: str = Field(pattern=r"^\d{5}-\d{3}$", examples=["67030-000"])
    peso_kg: float = Field(gt=0, le=1000, examples=[2.5])
    modalidade: Modalidade = Field(examples=["CONVENCIONAL"])


class AtualizarStatusDTO(_Entrada):
    novo_status: StatusEncomenda = Field(examples=["EM_TRANSITO"])
    localizacao_atual: str = Field(
        min_length=2, max_length=120, examples=["Centro de Distribuição Ananindeua"]
    )


class MovimentacaoDTO(BaseModel):
    status: StatusEncomenda
    localizacao: str
    data_hora: datetime


class EncomendaDTO(BaseModel):
    id_encomenda: str = Field(examples=["3f2c9a1e-7b5d-4c1a-9e8f-2a6b4d0c1e77"])
    codigo_rastreio: str = Field(examples=["LOG-889123"])
    destinatario_nome: str
    cep_destino: str
    peso_kg: float
    modalidade: Modalidade
    valor_frete: float
    status: StatusEncomenda
    data_criacao: datetime
    historico: list[MovimentacaoDTO] = []


class CancelamentoDTO(BaseModel):
    mensagem: str = Field(examples=["Encomenda cancelada com sucesso."])
    id_encomenda: str
    status: StatusEncomenda = Field(examples=["CANCELADO"])


class ErroPadronizadoDTO(BaseModel):
    codigo_erro: str = Field(examples=["RECURSO_NAO_ENCONTRADO"])
    mensagem: str = Field(examples=["Descrição clara do erro ocorrido."])
    timestamp: datetime = Field(examples=["2026-11-05T14:30:00Z"])
