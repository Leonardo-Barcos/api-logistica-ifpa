"""Camada de persistência (SQLite).

Toda consulta por código de rastreio ou por id também filtra por cliente_id.
Não existe função que busque uma encomenda só pelo identificador, então
nenhuma rota consegue, nem por descuido, devolver dados de outro cliente.

O mapeamento linha -> dicionário fica aqui, separado dos DTOs: se uma coluna
for renomeada, só este arquivo muda e o contrato público continua igual.

Observação: no plano gratuito do Render o disco do container é efêmero; o
banco é recriado a cada novo deploy ou reinício da instância.
"""
import secrets
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .schemas import CriarEncomendaDTO, StatusEncomenda

ESQUEMA = """
CREATE TABLE IF NOT EXISTS encomendas (
    id_encomenda      TEXT PRIMARY KEY,
    codigo_rastreio   TEXT NOT NULL UNIQUE,
    cliente_id        TEXT NOT NULL,
    destinatario_nome TEXT NOT NULL,
    cep_destino       TEXT NOT NULL,
    peso_kg           REAL NOT NULL,
    modalidade        TEXT NOT NULL,
    valor_frete       REAL NOT NULL,
    status            TEXT NOT NULL,
    data_criacao      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_encomendas_cliente ON encomendas (cliente_id);

CREATE TABLE IF NOT EXISTS movimentacoes (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    id_encomenda TEXT NOT NULL REFERENCES encomendas (id_encomenda),
    status       TEXT NOT NULL,
    localizacao  TEXT NOT NULL,
    data_hora    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_mov_encomenda ON movimentacoes (id_encomenda, id);
"""

LOCAL_REGISTRO = "Registro no sistema LogiCloud"


def _agora() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


class EncomendaRepository:
    def __init__(self, caminho: str):
        self.caminho = caminho
        Path(caminho).parent.mkdir(parents=True, exist_ok=True)
        with self._conexao() as con:
            con.execute("PRAGMA journal_mode=WAL")
            con.executescript(ESQUEMA)

    @contextmanager
    def _conexao(self):
        con = sqlite3.connect(self.caminho, timeout=5)
        con.row_factory = sqlite3.Row
        try:
            yield con
            con.commit()
        except Exception:
            con.rollback()
            raise
        finally:
            con.close()

    def _montar(self, con: sqlite3.Connection, linha: sqlite3.Row) -> dict:
        historico = con.execute(
            "SELECT status, localizacao, data_hora FROM movimentacoes "
            "WHERE id_encomenda = ? ORDER BY id",
            (linha["id_encomenda"],),
        ).fetchall()
        return {
            "id_encomenda": linha["id_encomenda"],
            "codigo_rastreio": linha["codigo_rastreio"],
            "destinatario_nome": linha["destinatario_nome"],
            "cep_destino": linha["cep_destino"],
            "peso_kg": linha["peso_kg"],
            "modalidade": linha["modalidade"],
            "valor_frete": linha["valor_frete"],
            "status": linha["status"],
            "data_criacao": linha["data_criacao"],
            "historico": [dict(m) for m in historico],
        }

    def criar(self, cliente_id: str, dados: CriarEncomendaDTO, valor_frete: float) -> dict:
        agora = _agora()
        id_encomenda = str(uuid.uuid4())
        with self._conexao() as con:
            while True:
                codigo = f"LOG-{secrets.randbelow(10**6):06d}"
                if not con.execute(
                    "SELECT 1 FROM encomendas WHERE codigo_rastreio = ?", (codigo,)
                ).fetchone():
                    break
            con.execute(
                "INSERT INTO encomendas VALUES (?,?,?,?,?,?,?,?,?,?)",
                (id_encomenda, codigo, cliente_id, dados.destinatario_nome,
                 dados.cep_destino, dados.peso_kg, dados.modalidade.value,
                 valor_frete, StatusEncomenda.REGISTRADO.value, agora),
            )
            con.execute(
                "INSERT INTO movimentacoes (id_encomenda, status, localizacao, data_hora) "
                "VALUES (?, ?, ?, ?)",
                (id_encomenda, StatusEncomenda.REGISTRADO.value, LOCAL_REGISTRO, agora),
            )
            linha = con.execute(
                "SELECT * FROM encomendas WHERE id_encomenda = ?", (id_encomenda,)
            ).fetchone()
            return self._montar(con, linha)

    def buscar_por_codigo(self, cliente_id: str, codigo_rastreio: str) -> dict | None:
        with self._conexao() as con:
            linha = con.execute(
                "SELECT * FROM encomendas WHERE codigo_rastreio = ? AND cliente_id = ?",
                (codigo_rastreio, cliente_id),
            ).fetchone()
            return self._montar(con, linha) if linha else None

    def buscar_por_id(self, cliente_id: str, id_encomenda: str) -> dict | None:
        with self._conexao() as con:
            linha = con.execute(
                "SELECT * FROM encomendas WHERE id_encomenda = ? AND cliente_id = ?",
                (id_encomenda, cliente_id),
            ).fetchone()
            return self._montar(con, linha) if linha else None

    def mudar_status(self, cliente_id: str, id_encomenda: str, status_atual: StatusEncomenda,
                     novo: StatusEncomenda, localizacao: str) -> bool:
        """Troca o status e grava a movimentação na mesma transação.

        A condição "status = status_atual" funciona como trava otimista: se outra
        requisição alterou a encomenda entre a leitura e a escrita, nada é gravado
        e a função retorna False.
        """
        with self._conexao() as con:
            alteradas = con.execute(
                "UPDATE encomendas SET status = ? "
                "WHERE id_encomenda = ? AND cliente_id = ? AND status = ?",
                (novo.value, id_encomenda, cliente_id, status_atual.value),
            ).rowcount
            if alteradas:
                con.execute(
                    "INSERT INTO movimentacoes (id_encomenda, status, localizacao, data_hora) "
                    "VALUES (?, ?, ?, ?)",
                    (id_encomenda, novo.value, localizacao, _agora()),
                )
            return alteradas == 1
