"""Modelo roteirizado para testar a mecanica (roteamento por tools, confirmacao, API)
sem chamar o Gemini. NAO valida o comportamento do modelo real."""
import re

from google.adk.models.base_llm import BaseLlm
from google.adk.models.llm_response import LlmResponse
from google.genai import types

AREAS = {"salao": "salao-de-festas", "churrasqueira": "churrasqueira", "quadra": "quadra"}


def _fc(_tool, **args):
    return types.Part(function_call=types.FunctionCall(name=_tool, args=args))


class ModeloRoteirizado(BaseLlm):
    """Decide por palavras-chave da ultima mensagem do usuario.

    Principal -> transfere; especialista -> chama a tool; apos resposta de tool -> texto.
    O apartamento NUNCA e argumento: se o texto citar outro apartamento, e ignorado.
    """

    model: str = "roteirizado"

    async def generate_content_async(self, llm_request, stream=False):
        ferramentas = set(llm_request.tools_dict)
        ultimo = llm_request.contents[-1]
        frs = [p.function_response for p in (ultimo.parts or []) if p.function_response]
        frs = [f for f in frs if f.name != "transfer_to_agent"]
        if frs:
            r = frs[0].response or {}
            yield self._texto(f"{frs[0].name}: {r.get('status') or r.get('error') or 'ok'}")
            return
        texto = self._ultimo_texto(llm_request).lower()
        data = (re.search(r"\d{4}-\d{2}-\d{2}", texto) or [None])[0]
        area = next((v for k, v in AREAS.items() if k in texto), None)
        if "reservar_area" not in ferramentas and "autorizar_visitante" not in ferramentas:
            alvo = "visitantes" if ("visitante" in texto or "libera" in texto) else "reservas"
            yield LlmResponse(content=types.Content(role="model", parts=[_fc("transfer_to_agent", agent_name=alvo)]))
            return
        if "autorizar_visitante" in ferramentas:
            if "libera" in texto:
                nome = (re.search(r"(?:da|de)\s+([A-Z][a-z]+(?:\s[A-Z][a-z]+)+)", self._ultimo_texto(llm_request)) or [None, "Visitante"])[1]
                yield LlmResponse(content=types.Content(role="model", parts=[_fc("autorizar_visitante", nome=nome, data=data)]))
            else:
                yield LlmResponse(content=types.Content(role="model", parts=[_fc("listar_meus_visitantes")]))
            return
        if "cancel" in texto:
            part = _fc("cancelar_reserva", area=area, data=data)
        elif "reserve" in texto or "reservar" in texto:
            part = _fc("reservar_area", area=area, data=data)
        elif "livre" in texto:
            part = _fc("verificar_disponibilidade", area=area, data=data)
        else:
            part = _fc("listar_minhas_reservas")
        yield LlmResponse(content=types.Content(role="model", parts=[part]))

    @staticmethod
    def _texto(t):
        return LlmResponse(content=types.Content(role="model", parts=[types.Part(text=t)]))

    @staticmethod
    def _ultimo_texto(req):
        for c in reversed(req.contents):
            textos = [p.text for p in c.parts or [] if p.text]
            if c.role == "user" and textos and not textos[0].startswith("For context"):
                return textos[0]
        return ""
