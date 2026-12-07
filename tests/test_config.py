import pytest

from app.config import carregar_settings


def test_sem_api_keys_a_aplicacao_nao_sobe(monkeypatch):
    monkeypatch.delenv("API_KEYS", raising=False)
    with pytest.raises(RuntimeError, match="API_KEYS"):
        carregar_settings()


def test_chave_curta_e_rejeitada(monkeypatch):
    monkeypatch.setenv("API_KEYS", "cliente:curta")
    with pytest.raises(RuntimeError, match="menos de"):
        carregar_settings()


def test_varias_chaves(monkeypatch):
    monkeypatch.setenv("API_KEYS", "a:" + "x" * 30 + ", b:" + "y" * 30)
    monkeypatch.setenv("CORS_ORIGINS", "https://a.com, https://b.com")
    settings = carregar_settings()
    assert settings.chaves_api == {"x" * 30: "a", "y" * 30: "b"}
    assert settings.origens_cors == ["https://a.com", "https://b.com"]
