"""Persistência em SQLite.

Toda consulta por código também filtra por cliente_id. Não existe função que
busque uma remessa só pelo código, então nenhuma rota consegue, nem por
descuido, devolver dados de outro cliente.

Observação: no plano gratuito do Render o disco do container é efêmero; o
banco é recriado a cada novo deploy ou reinício da instância.
"""
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from .schemas import CotacaoFreteOut, RemessaIn, StatusRemessa

ALFABETO_CODIGO = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # sem 0/O e 1/I

ESQUEMA = """
CREATE TABLE IF NOT EXISTS remessas (
    codigo          TEXT PRIMARY KEY,
    cliente_id      TEXT NOT NULL,
    destinatario    TEXT NOT NULL,
    descricao       TEXT,
    origem_cidade   TEXT NOT NULL,
    origem_uf       TEXT NOT NULL,
    destino_cidade  TEXT NOT NULL,
    destino_uf      TEXT NOT NULL,
    peso_kg         REAL NOT NULL,
    volumes         INTEGER NOT NULL,
    valor_declarado REAL NOT NULL,
    modalidade      TEXT NOT NULL,
    status          TEXT NOT NULL,
    faixa           TEXT NOT NULL,
    valor_frete     REAL NOT NULL,
    valor_seguro    REAL NOT NULL,
    valor_total     REAL NOT NULL,
    prazo_dias      INTEGER NOT NULL,
    criada_em       TEXT NOT NULL,
    atualizada_em   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_remessas_cliente ON remessas (cliente_id, criada_em);

CREATE TABLE IF NOT EXISTS eventos (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    codigo        TEXT NOT NULL REFERENCES remessas (codigo),
    status        TEXT NOT NULL,
    local         TEXT NOT NULL,
    observacao    TEXT,
    registrado_em TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_eventos_codigo ON eventos (codigo, id);
"""


def _agora() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def gerar_codigo() -> str:
    """Código de rastreio aleatório (ex.: LG7KQ2MXP9TB), não sequencial."""
    return "LG" + "".join(secrets.choice(ALFABETO_CODIGO) for _ in range(10))


class RemessaRepository:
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

    @staticmethod
    def _montar(linha: sqlite3.Row, eventos: list[sqlite3.Row]) -> dict:
        return {
            "codigo": linha["codigo"],
            "destinatario": linha["destinatario"],
            "descricao": linha["descricao"],
            "origem": {"cidade": linha["origem_cidade"], "uf": linha["origem_uf"]},
            "destino": {"cidade": linha["destino_cidade"], "uf": linha["destino_uf"]},
            "peso_kg": linha["peso_kg"],
            "volumes": linha["volumes"],
            "valor_declarado": linha["valor_declarado"],
            "modalidade": linha["modalidade"],
            "status": linha["status"],
            "frete": {
                "faixa": linha["faixa"],
                "valor_frete": linha["valor_frete"],
                "valor_seguro": linha["valor_seguro"],
                "valor_total": linha["valor_total"],
                "prazo_dias_uteis": linha["prazo_dias"],
            },
            "criada_em": linha["criada_em"],
            "atualizada_em": linha["atualizada_em"],
            "eventos": [dict(e) for e in eventos],
        }

    def _eventos(self, con: sqlite3.Connection, codigo: str) -> list[sqlite3.Row]:
        return con.execute(
            "SELECT status, local, observacao, registrado_em FROM eventos "
            "WHERE codigo = ? ORDER BY id",
            (codigo,),
        ).fetchall()

    def criar(self, cliente_id: str, dados: RemessaIn, frete: CotacaoFreteOut) -> dict:
        agora = _agora()
        with self._conexao() as con:
            while True:
                codigo = gerar_codigo()
                existe = con.execute(
                    "SELECT 1 FROM remessas WHERE codigo = ?", (codigo,)
                ).fetchone()
                if not existe:
                    break
            con.execute(
                "INSERT INTO remessas VALUES "
                "(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    codigo, cliente_id, dados.destinatario, dados.descricao,
                    dados.origem.cidade, dados.origem.uf.value,
                    dados.destino.cidade, dados.destino.uf.value,
                    dados.peso_kg, dados.volumes, dados.valor_declarado,
                    dados.modalidade.value, StatusRemessa.CRIADA.value,
                    frete.faixa, frete.valor_frete, frete.valor_seguro,
                    frete.valor_total, frete.prazo_dias_uteis, agora, agora,
                ),
            )
            con.execute(
                "INSERT INTO eventos (codigo, status, local, observacao, registrado_em) "
                "VALUES (?, ?, ?, ?, ?)",
                (codigo, StatusRemessa.CRIADA.value, f"{dados.origem.cidade} - "
                 f"{dados.origem.uf.value}", "Remessa registrada pelo cliente", agora),
            )
        return self.buscar(cliente_id, codigo)

    def listar(self, cliente_id: str, status: StatusRemessa | None,
               limite: int, deslocamento: int) -> list[dict]:
        sql = "SELECT * FROM remessas WHERE cliente_id = ?"
        params: list = [cliente_id]
        if status:
            sql += " AND status = ?"
            params.append(status.value)
        sql += " ORDER BY criada_em DESC, codigo LIMIT ? OFFSET ?"
        params += [limite, deslocamento]
        with self._conexao() as con:
            linhas = con.execute(sql, params).fetchall()
            return [self._montar(l, []) for l in linhas]

    def buscar(self, cliente_id: str, codigo: str) -> dict | None:
        with self._conexao() as con:
            linha = con.execute(
                "SELECT * FROM remessas WHERE codigo = ? AND cliente_id = ?",
                (codigo, cliente_id),
            ).fetchone()
            if linha is None:
                return None
            return self._montar(linha, self._eventos(con, codigo))

    def atualizar_dados(self, cliente_id: str, codigo: str, dados: RemessaIn,
                        frete: CotacaoFreteOut) -> bool:
        """Só altera remessas ainda em CRIADA. Retorna False se o status mudou."""
        with self._conexao() as con:
            return con.execute(
                "UPDATE remessas SET destinatario=?, descricao=?, origem_cidade=?, "
                "origem_uf=?, destino_cidade=?, destino_uf=?, peso_kg=?, volumes=?, "
                "valor_declarado=?, modalidade=?, faixa=?, valor_frete=?, "
                "valor_seguro=?, valor_total=?, prazo_dias=?, atualizada_em=? "
                "WHERE codigo = ? AND cliente_id = ? AND status = 'CRIADA'",
                (
                    dados.destinatario, dados.descricao, dados.origem.cidade,
                    dados.origem.uf.value, dados.destino.cidade, dados.destino.uf.value,
                    dados.peso_kg, dados.volumes, dados.valor_declarado,
                    dados.modalidade.value, frete.faixa, frete.valor_frete,
                    frete.valor_seguro, frete.valor_total, frete.prazo_dias_uteis,
                    _agora(), codigo, cliente_id,
                ),
            ).rowcount == 1

    def registrar_evento(self, cliente_id: str, codigo: str, status_atual: StatusRemessa,
                         novo: StatusRemessa, local: str, observacao: str | None) -> bool:
        """Troca o status e grava o evento na mesma transação.

        A condição "status = status_atual" funciona como trava otimista: se outra
        requisição alterou a remessa entre a leitura e a escrita, nada é gravado
        e a função retorna False.
        """
        agora = _agora()
        with self._conexao() as con:
            alteradas = con.execute(
                "UPDATE remessas SET status = ?, atualizada_em = ? "
                "WHERE codigo = ? AND cliente_id = ? AND status = ?",
                (novo.value, agora, codigo, cliente_id, status_atual.value),
            ).rowcount
            if alteradas:
                con.execute(
                    "INSERT INTO eventos (codigo, status, local, observacao, registrado_em) "
                    "VALUES (?, ?, ?, ?, ?)",
                    (codigo, novo.value, local, observacao, agora),
                )
            return alteradas == 1
