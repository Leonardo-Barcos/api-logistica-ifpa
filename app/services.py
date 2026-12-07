"""Regras de negócio da LogiCloud: cálculo de frete e máquina de estados."""
from decimal import ROUND_HALF_UP, Decimal

from .erros import ErroAPI
from .schemas import Modalidade, StatusEncomenda

# modalidade: (tarifa base, valor por kg), conforme a ficha do domínio
TABELA_FRETE = {
    Modalidade.CONVENCIONAL: (Decimal("15.00"), Decimal("5.00")),
    Modalidade.EXPRESSO: (Decimal("25.00"), Decimal("10.00")),
}

STATUS_FINAIS = {StatusEncomenda.ENTREGUE, StatusEncomenda.CANCELADO}

# REGISTRADO -> EM_TRANSITO -> SAIU_PARA_ENTREGA -> ENTREGUE (ou CANCELADO)
PROXIMO_STATUS = {
    StatusEncomenda.REGISTRADO: StatusEncomenda.EM_TRANSITO,
    StatusEncomenda.EM_TRANSITO: StatusEncomenda.SAIU_PARA_ENTREGA,
    StatusEncomenda.SAIU_PARA_ENTREGA: StatusEncomenda.ENTREGUE,
}


def calcular_frete(peso_kg: float, modalidade: Modalidade) -> float:
    base, por_kg = TABELA_FRETE[modalidade]
    valor = base + por_kg * Decimal(str(peso_kg))
    return float(valor.quantize(Decimal("0.01"), ROUND_HALF_UP))


def validar_transicao(atual: StatusEncomenda, novo: StatusEncomenda) -> None:
    """Aceita o próximo status do fluxo, o cancelamento, ou o mesmo status
    (atualização só de localização, por exemplo entre dois centros de
    distribuição durante o trânsito)."""
    if atual in STATUS_FINAIS:
        raise ErroAPI(
            400, "STATUS_FINAL",
            f"A encomenda está {atual.value} e não pode mais ter o status alterado.",
        )
    permitidos = {atual, StatusEncomenda.CANCELADO, PROXIMO_STATUS[atual]}
    if novo not in permitidos:
        opcoes = ", ".join(sorted(s.value for s in permitidos))
        raise ErroAPI(
            400, "TRANSICAO_INVALIDA",
            f"Não é possível passar de {atual.value} para {novo.value}. "
            f"Status aceitos agora: {opcoes}.",
        )
