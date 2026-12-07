import os
import tempfile

import pytest
from fastapi.testclient import TestClient

CHAVE_A = "chave-teste-cliente-a-0123456789"
CHAVE_B = "chave-teste-cliente-b-9876543210"

# app.main cria uma instância ao ser importado; ela precisa de um ambiente válido.
os.environ["API_KEYS"] = f"loja-belem:{CHAVE_A}"
os.environ["DB_PATH"] = os.path.join(tempfile.mkdtemp(), "import.db")

from app.config import Settings  # noqa: E402
from app.main import create_app  # noqa: E402


@pytest.fixture
def client(tmp_path):
    settings = Settings(
        chaves_api={CHAVE_A: "loja-belem", CHAVE_B: "distribuidora-maraba"},
        origens_cors=["*"],
        caminho_banco=str(tmp_path / "teste.db"),
    )
    return TestClient(create_app(settings), raise_server_exceptions=False)


@pytest.fixture
def encomenda_valida():
    return {
        "destinatario_nome": "Maria Souza",
        "cep_destino": "67030-000",
        "peso_kg": 2.5,
        "modalidade": "CONVENCIONAL",
    }
