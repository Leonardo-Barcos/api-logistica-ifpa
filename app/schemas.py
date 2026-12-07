"""DTOs de entrada e saída.

Os DTOs de entrada usam extra="forbid": um campo que não faz parte do
contrato (por exemplo "cliente_id" ou "status") gera 422 em vez de ser
aceito em silêncio. Assim o cliente não consegue atribuir a si mesmo um
dono ou um status diferente do permitido (mass assignment).
"""
from datetime import datetime
from enum import Enum

from pydantic import BaseModel, ConfigDict, Field


REGIOES = {
    "NORTE": ("AC", "AM", "AP", "PA", "RO", "RR", "TO"),
    "NORDESTE": ("AL", "BA", "CE", "MA", "PB", "PE", "PI", "RN", "SE"),
    "CENTRO-OESTE": ("DF", "GO", "MS", "MT"),
    "SUDESTE": ("ES", "MG", "RJ", "SP"),
    "SUL": ("PR", "RS", "SC"),
}

UF = Enum("UF", {uf: uf for ufs in REGIOES.values() for uf in sorted(ufs)}, type=str)


class Modalidade(str, Enum):
    PADRAO = "PADRAO"
    EXPRESSA = "EXPRESSA"


class StatusRemessa(str, Enum):
    CRIADA = "CRIADA"
    COLETADA = "COLETADA"
    EM_TRANSITO = "EM_TRANSITO"
    SAIU_PARA_ENTREGA = "SAIU_PARA_ENTREGA"
    ENTREGUE = "ENTREGUE"
    CANCELADA = "CANCELADA"


class _Entrada(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)


class Endereco(_Entrada):
    cidade: str = Field(min_length=2, max_length=80, examples=["Ananindeua"])
    uf: UF = Field(examples=["PA"])


class CotacaoFreteIn(_Entrada):
    origem: Endereco
    destino: Endereco
    peso_kg: float = Field(gt=0, le=1000, examples=[12.5])
    valor_declarado: float = Field(ge=0, le=1_000_000, examples=[850.0])
    modalidade: Modalidade = Modalidade.PADRAO


class RemessaIn(CotacaoFreteIn):
    destinatario: str = Field(min_length=3, max_length=120, examples=["Maria Souza"])
    volumes: int = Field(default=1, ge=1, le=100)
    descricao: str | None = Field(default=None, max_length=200, examples=["Peças de reposição"])


class EventoIn(_Entrada):
    status: StatusRemessa = Field(examples=["COLETADA"])
    local: str = Field(min_length=2, max_length=120, examples=["CD Ananindeua - PA"])
    observacao: str | None = Field(default=None, max_length=200)


class CotacaoFreteOut(BaseModel):
    faixa: str
    valor_frete: float
    valor_seguro: float
    valor_total: float
    prazo_dias_uteis: int


class EventoOut(BaseModel):
    status: StatusRemessa
    local: str
    observacao: str | None
    registrado_em: datetime


class RemessaOut(BaseModel):
    codigo: str
    destinatario: str
    descricao: str | None
    origem: Endereco
    destino: Endereco
    peso_kg: float
    volumes: int
    valor_declarado: float
    modalidade: Modalidade
    status: StatusRemessa
    frete: CotacaoFreteOut
    criada_em: datetime
    atualizada_em: datetime
    eventos: list[EventoOut] = []


class ErroOut(BaseModel):
    status: int
    erro: str
    detalhe: str | list
