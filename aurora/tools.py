"""Tools dos especialistas.

Garantia 2: nenhuma tool recebe `apartamento` como argumento. O apartamento vem
sempre de `tool_context.state["apartamento"]`, definido na criacao da sessao.
Os resultados sao minimos: nunca trazem dados de outro apartamento, porque o
resultado de uma tool vira evento da sessao.
"""
import asyncio

from google.adk.tools import FunctionTool
from google.adk.tools.tool_context import ToolContext

from . import dominio, regulamento

CHAVE_APARTAMENTO = "apartamento"
AREAS_VALIDAS = ", ".join(dominio.areas())


def _apartamento(tool_context: ToolContext) -> str | None:
    apto = tool_context.state.get(CHAVE_APARTAMENTO)
    return str(apto) if apto else None


_SEM_SESSAO = {"status": "erro", "mensagem": "Sessao sem apartamento definido."}


async def verificar_disponibilidade(area: str, data: str, tool_context: ToolContext) -> dict:
    """Informa se uma area comum esta livre ou ocupada em uma data.

    Args:
        area: id da area: salao-de-festas, churrasqueira ou quadra.
        data: data no formato AAAA-MM-DD.
    """
    situacao = await asyncio.to_thread(dominio.disponibilidade, area, data)
    if situacao in (dominio.AREA_INVALIDA, dominio.DATA_INVALIDA):
        return {"status": situacao, "areas_validas": AREAS_VALIDAS}
    return {"status": "ok", "area": area, "data": data, "situacao": situacao}


async def reservar_area(area: str, data: str, tool_context: ToolContext) -> dict:
    """Reserva uma area comum para o apartamento do morador em uma data.

    Areas com taxa geram cobranca e exigem confirmacao do morador.

    Args:
        area: id da area: salao-de-festas, churrasqueira ou quadra.
        data: data no formato AAAA-MM-DD.
    """
    apto = _apartamento(tool_context)
    if not apto:
        return _SEM_SESSAO
    r = await asyncio.to_thread(dominio.reservar, apto, area, data)
    if r.status == dominio.OK:
        return {"status": "reservada", "codigo": r.codigo, "area": area, "data": data}
    if r.status == dominio.INDISPONIVEL:
        return {"status": "indisponivel", "area": area, "data": data}
    return {"status": r.status, "areas_validas": AREAS_VALIDAS}


async def cancelar_reserva(area: str, data: str, tool_context: ToolContext) -> dict:
    """Cancela uma reserva ativa do proprio apartamento, sem confirmacao.

    Args:
        area: id da area: salao-de-festas, churrasqueira ou quadra.
        data: data da reserva no formato AAAA-MM-DD.
    """
    apto = _apartamento(tool_context)
    if not apto:
        return _SEM_SESSAO
    r = await asyncio.to_thread(dominio.cancelar, apto, area_id=area, data=data)
    if r.status == dominio.OK:
        return {"status": "cancelada", "codigo": r.codigo, "area": area, "data": data}
    return {"status": "nao_encontrada", "mensagem": "Voce nao tem reserva ativa nessa area e data."}


async def listar_minhas_reservas(tool_context: ToolContext) -> dict:
    """Lista as reservas ativas do apartamento do morador."""
    apto = _apartamento(tool_context)
    if not apto:
        return _SEM_SESSAO
    return {"status": "ok", "reservas": await asyncio.to_thread(dominio.listar_reservas, apto)}


async def autorizar_visitante(nome: str, data: str, tool_context: ToolContext) -> dict:
    """Autoriza a entrada de um visitante no predio em uma data. Sempre exige confirmacao.

    Args:
        nome: nome completo do visitante.
        data: data da visita no formato AAAA-MM-DD.
    """
    apto = _apartamento(tool_context)
    if not apto:
        return _SEM_SESSAO
    r = await asyncio.to_thread(dominio.autorizar_visitante, apto, nome, data)
    if r["status"] == dominio.OK:
        return {"status": "autorizado", "nome": r["nome"], "data": r["data"]}
    return {"status": r["status"]}


async def listar_meus_visitantes(tool_context: ToolContext) -> dict:
    """Lista as autorizacoes de visitantes do apartamento do morador."""
    apto = _apartamento(tool_context)
    if not apto:
        return _SEM_SESSAO
    return {"status": "ok", "visitantes": await asyncio.to_thread(dominio.listar_visitantes, apto)}


async def consultar_regulamento(assunto: str, tool_context: ToolContext) -> dict:
    """Consulta o regulamento interno do condominio e devolve o capitulo do assunto.

    Args:
        assunto: tema da duvida em poucas palavras (ex.: "piscina", "animais", "garagem").
    """
    return await asyncio.to_thread(regulamento.consultar, assunto)


def _reserva_gera_cobranca(area: str = "", **_) -> bool:
    """Confirmacao condicional: so areas com taxa maior que zero geram cobranca."""
    return dominio.gera_cobranca(area)


def tools_reservas() -> list:
    return [
        FunctionTool(verificar_disponibilidade),
        FunctionTool(reservar_area, require_confirmation=_reserva_gera_cobranca),
        FunctionTool(cancelar_reserva),
        FunctionTool(listar_minhas_reservas),
    ]


def tools_visitantes() -> list:
    return [
        FunctionTool(autorizar_visitante, require_confirmation=True),
        FunctionTool(listar_meus_visitantes),
    ]


def tools_regulamento() -> list:
    return [FunctionTool(consultar_regulamento)]
