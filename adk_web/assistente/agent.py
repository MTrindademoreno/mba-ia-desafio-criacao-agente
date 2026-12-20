"""Entrada do `adk web` (somente desenvolvimento): mesmos agentes, tools e App da API.

Diferenca unica: o `adk web` nao permite informar o apartamento ao criar a sessao.
Aqui, se a sessao ainda nao tem apartamento no state, usamos o de APARTAMENTO_ADK_WEB
(padrao 101). Na API real o apartamento so entra na criacao da sessao (POST /sessoes).

Uso: uv run python -m google.adk.cli web adk_web
"""
import os

from google.adk.apps import App
from google.adk.apps.app import ResumabilityConfig

from aurora.agentes import construir_agentes


def _definir_apartamento(callback_context):
    if not callback_context.state.get("apartamento"):
        callback_context.state["apartamento"] = os.environ.get("APARTAMENTO_ADK_WEB", "101")
    return None


_raiz = construir_agentes()
_raiz.before_agent_callback = _definir_apartamento

app = App(
    name="assistente",
    root_agent=_raiz,
    resumability_config=ResumabilityConfig(is_resumable=True),
)
