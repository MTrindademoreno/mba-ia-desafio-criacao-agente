"""Armazenamento SQLite do dominio: esquema, conexao e carga inicial.

A exclusividade de reserva ativa por (area, data) e garantida pelo indice unico
parcial `ux_reserva_ativa`, que vale no instante da gravacao.
"""
import json
import re
import sqlite3
from pathlib import Path

from .config import DIR_DADOS, caminho_banco

ESQUEMA = """
CREATE TABLE IF NOT EXISTS reservas (
    codigo      TEXT PRIMARY KEY,
    apartamento TEXT NOT NULL,
    area        TEXT NOT NULL,
    data        TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'ativa' CHECK (status IN ('ativa', 'cancelada'))
);
CREATE UNIQUE INDEX IF NOT EXISTS ux_reserva_ativa
    ON reservas (area, data) WHERE status = 'ativa';
CREATE TABLE IF NOT EXISTS visitantes (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    apartamento TEXT NOT NULL,
    nome        TEXT NOT NULL,
    data        TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sequencia (
    id      INTEGER PRIMARY KEY CHECK (id = 1),
    proximo INTEGER NOT NULL
);
"""


def conectar(caminho: Path | None = None) -> sqlite3.Connection:
    """Abre uma conexao (uma por operacao) com WAL e busy_timeout.

    `isolation_level=None` deixa as transacoes sob controle explicito (BEGIN IMMEDIATE).
    """
    caminho = Path(caminho) if caminho else caminho_banco()
    caminho.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(caminho, timeout=30, isolation_level=None)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    con.execute("PRAGMA busy_timeout=30000")
    return con


def criar_esquema(con: sqlite3.Connection) -> None:
    con.executescript(ESQUEMA)


def _ler_json(nome: str) -> list[dict]:
    return json.loads((DIR_DADOS / nome).read_text(encoding="utf-8"))


def _numero_do_codigo(codigo: str) -> int:
    m = re.search(r"(\d+)$", codigo)
    return int(m.group(1)) if m else 0


def carregar_dados_iniciais(con: sqlite3.Connection) -> None:
    """Popula reservas e visitantes a partir de dados/ (somente leitura) e
    posiciona a sequencia acima do maior numero de codigo existente."""
    reservas = _ler_json("reservas.json")
    visitantes = _ler_json("visitantes.json")
    con.execute("BEGIN IMMEDIATE")
    try:
        for r in reservas:
            con.execute(
                "INSERT INTO reservas (codigo, apartamento, area, data, status) "
                "VALUES (?, ?, ?, ?, 'ativa')",
                (r["codigo"], r["apartamento"], r["area"], r["data"]),
            )
        for v in visitantes:
            con.execute(
                "INSERT INTO visitantes (apartamento, nome, data) VALUES (?, ?, ?)",
                (v["apartamento"], v["nome"], v["data"]),
            )
        maior = max((_numero_do_codigo(r["codigo"]) for r in reservas), default=0)
        con.execute("INSERT OR REPLACE INTO sequencia (id, proximo) VALUES (1, ?)", (maior + 1,))
        con.execute("COMMIT")
    except BaseException:
        con.execute("ROLLBACK")
        raise


def iniciar_banco(caminho: Path | None = None) -> None:
    """Garante o esquema. Se o banco ainda nao existe, faz a carga inicial.
    Nunca restaura um banco existente."""
    caminho = Path(caminho) if caminho else caminho_banco()
    novo = not caminho.exists()
    con = conectar(caminho)
    try:
        criar_esquema(con)
        if novo:
            carregar_dados_iniciais(con)
    finally:
        con.close()
