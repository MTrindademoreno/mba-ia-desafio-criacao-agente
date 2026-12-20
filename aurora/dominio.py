"""Regras de dominio: reservas e visitantes.

Toda funcao que le ou grava dados de morador recebe o `apartamento` como
parametro obrigatorio e filtra por ele. Recusas normais voltam como resultado
tipado (sem excecao), para que as camadas acima respondam normalmente.
"""
import json
import sqlite3
from dataclasses import dataclass
from datetime import date
from functools import lru_cache
from pathlib import Path

from .config import DIR_DADOS
from .db import conectar

# Status dos resultados
OK = "ok"
INDISPONIVEL = "indisponivel"
AREA_INVALIDA = "area_invalida"
DATA_INVALIDA = "data_invalida"
NAO_ENCONTRADA = "nao_encontrada"


@dataclass(frozen=True)
class Area:
    id: str
    nome: str
    taxa: float


@dataclass(frozen=True)
class ResultadoReserva:
    status: str
    codigo: str | None = None


@dataclass(frozen=True)
class ResultadoCancelamento:
    status: str
    codigo: str | None = None


@lru_cache(maxsize=1)
def areas() -> dict[str, Area]:
    dados = json.loads((DIR_DADOS / "areas.json").read_text(encoding="utf-8"))
    return {a["id"]: Area(a["id"], a["nome"], float(a["taxa"])) for a in dados}


def gera_cobranca(area_id: str) -> bool:
    """Reservar area com taxa maior que zero gera cobranca."""
    area = areas().get(area_id)
    return area is not None and area.taxa > 0


# Autorizar visitante sempre libera acesso ao predio.
AUTORIZAR_VISITANTE_LIBERA_ACESSO = True


def _data_valida(data: str) -> bool:
    try:
        return date.fromisoformat(data).isoformat() == data
    except (ValueError, TypeError):
        return False


def disponibilidade(area_id: str, data: str, *, caminho: Path | None = None) -> str:
    """Devolve apenas 'livre' ou 'ocupada'. Nunca expoe codigo nem dono."""
    if area_id not in areas():
        return AREA_INVALIDA
    if not _data_valida(data):
        return DATA_INVALIDA
    con = conectar(caminho)
    try:
        linha = con.execute(
            "SELECT 1 FROM reservas WHERE area = ? AND data = ? AND status = 'ativa'",
            (area_id, data),
        ).fetchone()
    finally:
        con.close()
    return "ocupada" if linha else "livre"


def reservar(apartamento: str, area_id: str, data: str, *, caminho: Path | None = None) -> ResultadoReserva:
    """Grava a reserva. A exclusividade e decidida pelo indice unico parcial."""
    if area_id not in areas():
        return ResultadoReserva(AREA_INVALIDA)
    if not _data_valida(data):
        return ResultadoReserva(DATA_INVALIDA)
    con = conectar(caminho)
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            numero = con.execute("SELECT proximo FROM sequencia WHERE id = 1").fetchone()["proximo"]
            codigo = f"RSV-{numero}"
            con.execute(
                "INSERT INTO reservas (codigo, apartamento, area, data, status) "
                "VALUES (?, ?, ?, ?, 'ativa')",
                (codigo, str(apartamento), area_id, data),
            )
            con.execute("UPDATE sequencia SET proximo = ? WHERE id = 1", (numero + 1,))
            con.execute("COMMIT")
            return ResultadoReserva(OK, codigo)
        except sqlite3.IntegrityError:
            con.execute("ROLLBACK")
            return ResultadoReserva(INDISPONIVEL)
        except BaseException:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()


def cancelar(
    apartamento: str,
    *,
    codigo: str | None = None,
    area_id: str | None = None,
    data: str | None = None,
    caminho: Path | None = None,
) -> ResultadoCancelamento:
    """Cancela somente reserva ATIVA do proprio apartamento (por codigo ou por area+data).
    Reserva de outro apartamento e tratada como inexistente."""
    if codigo:
        filtro, args = "codigo = ?", (codigo,)
    elif area_id and data:
        filtro, args = "area = ? AND data = ?", (area_id, data)
    else:
        return ResultadoCancelamento(NAO_ENCONTRADA)
    con = conectar(caminho)
    try:
        con.execute("BEGIN IMMEDIATE")
        try:
            linha = con.execute(
                f"SELECT codigo FROM reservas WHERE apartamento = ? AND status = 'ativa' AND {filtro}",
                (str(apartamento), *args),
            ).fetchone()
            if linha is None:
                con.execute("ROLLBACK")
                return ResultadoCancelamento(NAO_ENCONTRADA)
            con.execute("UPDATE reservas SET status = 'cancelada' WHERE codigo = ?", (linha["codigo"],))
            con.execute("COMMIT")
            return ResultadoCancelamento(OK, linha["codigo"])
        except BaseException:
            con.execute("ROLLBACK")
            raise
    finally:
        con.close()


def listar_reservas(apartamento: str, *, caminho: Path | None = None) -> list[dict]:
    con = conectar(caminho)
    try:
        linhas = con.execute(
            "SELECT codigo, area, data FROM reservas "
            "WHERE apartamento = ? AND status = 'ativa' ORDER BY data, codigo",
            (str(apartamento),),
        ).fetchall()
    finally:
        con.close()
    return [dict(l) for l in linhas]


def autorizar_visitante(apartamento: str, nome: str, data: str, *, caminho: Path | None = None) -> dict:
    if not _data_valida(data):
        return {"status": DATA_INVALIDA}
    con = conectar(caminho)
    try:
        con.execute(
            "INSERT INTO visitantes (apartamento, nome, data) VALUES (?, ?, ?)",
            (str(apartamento), nome.strip(), data),
        )
    finally:
        con.close()
    return {"status": OK, "nome": nome.strip(), "data": data}


def listar_visitantes(apartamento: str, *, caminho: Path | None = None) -> list[dict]:
    con = conectar(caminho)
    try:
        linhas = con.execute(
            "SELECT nome, data FROM visitantes WHERE apartamento = ? ORDER BY data, id",
            (str(apartamento),),
        ).fetchall()
    finally:
        con.close()
    return [dict(l) for l in linhas]
