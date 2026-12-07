"""Regras de negócio: cálculo de frete e ciclo de vida da remessa."""
from decimal import ROUND_HALF_UP, Decimal
from math import ceil

from .schemas import REGIOES, CotacaoFreteIn, CotacaoFreteOut, Modalidade, StatusRemessa

REGIAO_DA_UF = {uf: regiao for regiao, ufs in REGIOES.items() for uf in ufs}

# faixa: (tarifa base, valor por kg, prazo em dias úteis na modalidade padrão)
TABELA_FRETE = {
    "LOCAL": (Decimal("18.00"), Decimal("1.20"), 2),
    "REGIONAL": (Decimal("28.00"), Decimal("1.90"), 4),
    "NACIONAL": (Decimal("45.00"), Decimal("3.10"), 7),
}
FATOR_EXPRESSA = Decimal("1.60")
ALIQUOTA_SEGURO = Decimal("0.005")  # 0,5% do valor declarado (ad valorem)
CENTAVO = Decimal("0.01")

TRANSICOES_VALIDAS = {
    StatusRemessa.CRIADA: {StatusRemessa.COLETADA, StatusRemessa.CANCELADA},
    StatusRemessa.COLETADA: {StatusRemessa.EM_TRANSITO},
    StatusRemessa.EM_TRANSITO: {StatusRemessa.SAIU_PARA_ENTREGA},
    StatusRemessa.SAIU_PARA_ENTREGA: {StatusRemessa.ENTREGUE, StatusRemessa.EM_TRANSITO},
    StatusRemessa.ENTREGUE: set(),
    StatusRemessa.CANCELADA: set(),
}


class TransicaoInvalida(Exception):
    pass


def _faixa(uf_origem: str, uf_destino: str) -> str:
    if uf_origem == uf_destino:
        return "LOCAL"
    if REGIAO_DA_UF[uf_origem] == REGIAO_DA_UF[uf_destino]:
        return "REGIONAL"
    return "NACIONAL"


def cotar_frete(dados: CotacaoFreteIn) -> CotacaoFreteOut:
    faixa = _faixa(dados.origem.uf.value, dados.destino.uf.value)
    base, por_kg, prazo = TABELA_FRETE[faixa]

    # Fração de quilo é cobrada como quilo cheio, como fazem as transportadoras.
    frete = base + por_kg * Decimal(ceil(dados.peso_kg))
    if dados.modalidade is Modalidade.EXPRESSA:
        frete *= FATOR_EXPRESSA
        prazo = ceil(prazo / 2)

    frete = frete.quantize(CENTAVO, ROUND_HALF_UP)
    seguro = (Decimal(str(dados.valor_declarado)) * ALIQUOTA_SEGURO).quantize(
        CENTAVO, ROUND_HALF_UP
    )
    return CotacaoFreteOut(
        faixa=faixa,
        valor_frete=float(frete),
        valor_seguro=float(seguro),
        valor_total=float(frete + seguro),
        prazo_dias_uteis=prazo,
    )


def validar_transicao(atual: StatusRemessa, novo: StatusRemessa) -> None:
    if novo not in TRANSICOES_VALIDAS[atual]:
        permitidos = ", ".join(sorted(s.value for s in TRANSICOES_VALIDAS[atual])) or "nenhum"
        raise TransicaoInvalida(
            f"Não é possível passar de {atual.value} para {novo.value}. "
            f"Próximos status permitidos: {permitidos}."
        )
