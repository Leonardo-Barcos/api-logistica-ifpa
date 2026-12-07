"""Configuração lida exclusivamente de variáveis de ambiente.

Nenhum segredo tem valor padrão no código: se API_KEYS não estiver definida,
a aplicação se recusa a subir (fail fast), em vez de rodar com uma chave
conhecida por qualquer pessoa que leia o repositório.
"""
import os
from dataclasses import dataclass, field

TAMANHO_MINIMO_CHAVE = 24


def _ler_chaves(bruto: str) -> dict[str, str]:
    """Converte "cliente_a:chave_a,cliente_b:chave_b" em {chave: cliente}."""
    chaves: dict[str, str] = {}
    for item in filter(None, (p.strip() for p in bruto.split(","))):
        cliente, sep, chave = item.partition(":")
        cliente, chave = cliente.strip(), chave.strip()
        if not sep or not cliente or not chave:
            raise RuntimeError(
                "API_KEYS mal formatada. Use: cliente_a:chave_a,cliente_b:chave_b"
            )
        if len(chave) < TAMANHO_MINIMO_CHAVE:
            raise RuntimeError(
                f"A chave do cliente '{cliente}' tem menos de "
                f"{TAMANHO_MINIMO_CHAVE} caracteres."
            )
        if chave in chaves:
            raise RuntimeError("Duas entradas de API_KEYS usam a mesma chave.")
        chaves[chave] = cliente
    return chaves


def _ler_lista(bruto: str) -> list[str]:
    return [p.strip() for p in bruto.split(",") if p.strip()]


@dataclass(frozen=True)
class Settings:
    chaves_api: dict[str, str] = field(repr=False)
    origens_cors: list[str]
    caminho_banco: str


def carregar_settings() -> Settings:
    chaves = _ler_chaves(os.getenv("API_KEYS", ""))
    if not chaves:
        raise RuntimeError(
            "Variável de ambiente API_KEYS não definida. "
            "Configure-a no painel do Render ou com 'docker run -e API_KEYS=...'."
        )
    return Settings(
        chaves_api=chaves,
        origens_cors=_ler_lista(os.getenv("CORS_ORIGINS", "*")),
        caminho_banco=os.getenv("DB_PATH", "data/logistica.db"),
    )
