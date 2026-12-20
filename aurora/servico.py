"""Servico de conversa: Runner/App do ADK, sessoes persistidas e confirmacoes.

Garantias implementadas aqui:
- G2: o apartamento entra no `state` da sessao na criacao e so ali.
- G1: `409` para confirmacao que nao esta pendente na sessao; a pendencia e
  derivada dos eventos persistidos (nao de memoria do processo).
- G3: sessoes em SQLite; apos reiniciar, basta recriar o servico.
"""
import asyncio
from pathlib import Path

from google.adk.agents import LlmAgent
from google.adk.apps import App
from google.adk.apps.app import ResumabilityConfig
from google.adk.runners import Runner
from google.adk.sessions.sqlite_session_service import SqliteSessionService
from google.genai import types

from .agentes import construir_agentes
from .config import caminho_sessoes

NOME_APP = "aurora"
USUARIO = "morador"  # o dono da sessao e o apartamento no state, nao este id
PEDIDO_CONFIRMACAO = "adk_request_confirmation"


class SessaoInexistente(Exception):
    pass


class ConfirmacaoInvalida(Exception):
    pass


class ModeloIndisponivel(Exception):
    """O modelo recusou ou falhou (por exemplo, limite de cota) antes de a acao ser executada."""


def _texto(events) -> str:
    partes = []
    for e in events:
        if e.partial or e.author == "user" or not e.content or not e.content.parts:
            continue
        for p in e.content.parts:
            if p.text and not p.thought:
                partes.append(p.text)
    return "\n".join(partes).strip()


def pendencias(events) -> list[dict]:
    """Pedidos `adk_request_confirmation` ainda sem resposta, em ordem."""
    pedidos: dict[str, dict] = {}
    respondidos: set[str] = set()
    for e in events:
        for fc in e.get_function_calls():
            if fc.name == PEDIDO_CONFIRMACAO:
                original = (fc.args or {}).get("originalFunctionCall", {})
                pedidos[fc.id] = {
                    "id": fc.id,
                    "acao": original.get("name", ""),
                    "detalhes": dict(original.get("args") or {}),
                }
        for fr in e.get_function_responses():
            if fr.name == PEDIDO_CONFIRMACAO:
                respondidos.add(fr.id)
    return [p for i, p in pedidos.items() if i not in respondidos]


def _como_indisponivel(erro: Exception) -> Exception:
    texto = f"{type(erro).__name__} {erro}"
    if "RESOURCE_EXHAUSTED" in texto or "ResourceExhausted" in texto or "429" in texto:
        return ModeloIndisponivel(texto[:200])
    return erro


class Servico:
    def __init__(self, raiz: LlmAgent | None = None, db_sessoes: Path | None = None):
        caminho = Path(db_sessoes) if db_sessoes else caminho_sessoes()
        caminho.parent.mkdir(parents=True, exist_ok=True)
        self.sessoes = SqliteSessionService(str(caminho))
        app = App(
            name=NOME_APP,
            root_agent=raiz or construir_agentes(),
            resumability_config=ResumabilityConfig(is_resumable=True),
        )
        self.runner = Runner(app=app, session_service=self.sessoes)
        self._travas: dict[str, asyncio.Lock] = {}

    def _trava(self, session_id: str) -> asyncio.Lock:
        return self._travas.setdefault(session_id, asyncio.Lock())

    async def _sessao(self, session_id: str):
        s = await self.sessoes.get_session(app_name=NOME_APP, user_id=USUARIO, session_id=session_id)
        if s is None:
            raise SessaoInexistente(session_id)
        return s

    async def criar_sessao(self, apartamento: str) -> str:
        s = await self.sessoes.create_session(
            app_name=NOME_APP, user_id=USUARIO, state={"apartamento": str(apartamento)}
        )
        return s.id

    async def _executar(self, session_id: str, mensagem: types.Content) -> dict:
        eventos_da_execucao = []
        async for ev in self.runner.run_async(
            user_id=USUARIO, session_id=session_id, new_message=mensagem
        ):
            eventos_da_execucao.append(ev)
        s = await self._sessao(session_id)
        return {"resposta": _texto(eventos_da_execucao), "confirmacoes_pendentes": pendencias(s.events)}

    async def enviar_mensagem(self, session_id: str, texto: str) -> dict:
        await self._sessao(session_id)
        async with self._trava(session_id):
            msg = types.Content(role="user", parts=[types.Part(text=texto)])
            try:
                return await self._executar(session_id, msg)
            except Exception as erro:
                raise _como_indisponivel(erro)

    async def responder_confirmacao(self, session_id: str, id_confirmacao: str, confirmado: bool) -> dict:
        await self._sessao(session_id)
        async with self._trava(session_id):
            s = await self._sessao(session_id)
            if id_confirmacao not in {p["id"] for p in pendencias(s.events)}:
                raise ConfirmacaoInvalida(id_confirmacao)
            msg = types.Content(
                role="user",
                parts=[
                    types.Part(
                        function_response=types.FunctionResponse(
                            id=id_confirmacao,
                            name=PEDIDO_CONFIRMACAO,
                            response={"confirmed": bool(confirmado)},
                        )
                    )
                ],
            )
            try:
                return await self._executar(session_id, msg)
            except Exception as erro:
                # A acao aprovada executa ANTES da chamada ao modelo que redige a resposta.
                # Se o modelo falhar depois disso, a acao ja valeu: responde 200.
                s = await self._sessao(session_id)
                if id_confirmacao in {p["id"] for p in pendencias(s.events)}:
                    raise _como_indisponivel(erro)
                return {
                    "resposta": "Acao executada, mas nao consegui redigir a resposta agora. Confira nas suas reservas e visitantes.",
                    "confirmacoes_pendentes": pendencias(s.events),
                }

    async def eventos(self, session_id: str) -> list[dict]:
        s = await self._sessao(session_id)
        return [e.model_dump(mode="json", exclude_none=True) for e in s.events]
