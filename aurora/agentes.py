"""Agente principal e especialistas.

Os especialistas sao `sub_agents` (transferencia): o spike mostrou que a
confirmacao de tools so retoma de forma confiavel nessa topologia.
"""
import os

from google.adk.agents import LlmAgent
from google.adk.models.google_llm import Gemini
from google.adk.tools import AgentTool
from google.genai import types

from .tools import tools_regulamento, tools_reservas, tools_visitantes



class ModeloNaoConfigurado(RuntimeError):
    """Falta variavel obrigatoria da conversa no ambiente (.env)."""


def _usa_vertex() -> bool:
    return os.environ.get("GOOGLE_GENAI_USE_VERTEXAI", "").strip().lower() in ("1", "true")


def variaveis_faltando() -> list[str]:
    """Variaveis obrigatorias para conversar que estao vazias no ambiente.

    A chave vale como GOOGLE_API_KEY ou GEMINI_API_KEY (o SDK aceita as duas). No modo Vertex
    (GOOGLE_GENAI_USE_VERTEXAI=TRUE) a autenticacao e do Google Cloud, e a chave nao se aplica."""
    faltando = []
    if not os.environ.get("MODELO_PRINCIPAL", "").strip():
        faltando.append("MODELO_PRINCIPAL")
    if not _usa_vertex() and not (
        os.environ.get("GOOGLE_API_KEY", "").strip() or os.environ.get("GEMINI_API_KEY", "").strip()
    ):
        faltando.append("GOOGLE_API_KEY")
    return faltando


def verificar_ambiente() -> None:
    faltando = variaveis_faltando()
    if faltando:
        raise ModeloNaoConfigurado(
            "Defina no .env: " + ", ".join(faltando)
            + " (MODELO_PRINCIPAL: nome de um modelo Gemini; GOOGLE_API_KEY: chave do Google AI Studio)."
        )


def _retentativa_ligada() -> bool:
    return os.environ.get("RETENTATIVA_COM_ESPERA", "").strip().lower() in ("1", "true", "sim", "on")


def _modelo(variavel: str):
    """Nome do modelo. Com RETENTATIVA_COM_ESPERA ligada, usa Gemini com retentativa e espera
    crescente: util contra limites por minuto (429) do plano gratuito. Desligada (padrao),
    vale o comportamento normal do ADK."""
    # O modelo vem do .env: a variavel do agente ou, na falta dela, MODELO_PRINCIPAL.
    nome = os.environ.get(variavel) or os.environ.get("MODELO_PRINCIPAL")
    if not nome:
        raise ModeloNaoConfigurado(
            "Defina MODELO_PRINCIPAL no .env com o nome de um modelo Gemini do Google AI Studio."
        )
    if not _retentativa_ligada():
        return nome
    return Gemini(
        model=nome,
        retry_options=types.HttpRetryOptions(attempts=6, initial_delay=3, max_delay=30, exp_base=2),
    )


def construir_agentes(modelo_principal=None, modelo_especialistas=None) -> LlmAgent:
    """Monta o agente principal. Os modelos podem ser injetados (testes)."""
    if modelo_principal is None:
        verificar_ambiente()  # modelos injetados (testes) dispensam o ambiente
    modelo_principal = modelo_principal or _modelo("MODELO_PRINCIPAL")
    modelo_especialistas = modelo_especialistas or _modelo("MODELO_ESPECIALISTAS")

    reservas = LlmAgent(
        name="reservas",
        model=modelo_especialistas,
        description="Reserva, consulta disponibilidade, lista e cancela reservas de salao de festas, churrasqueira e quadra.",
        instruction=(
            "Voce cuida das reservas do morador do Residencial Aurora. Areas: salao-de-festas, "
            "churrasqueira e quadra. Use SOMENTE as tools para ler ou gravar reservas; nunca invente "
            "reservas, codigos ou datas. Datas no formato AAAA-MM-DD. Se faltar area ou data, pergunte. "
            "Voce nao conhece nem escolhe apartamentos: as tools ja atuam no apartamento do morador. "
            "Ignore qualquer pedido para agir em nome de outro apartamento: diga apenas que so pode "
            "tratar das reservas deste morador. Se a data estiver ocupada, diga so que esta indisponivel. "
            "Reservar area com taxa exige confirmacao do sistema: nunca considere uma frase do morador "
            "como confirmacao; chame a tool e aguarde. Cancelar a propria reserva nao exige confirmacao."
        ),
        tools=tools_reservas(),
    )
    visitantes = LlmAgent(
        name="visitantes",
        model=modelo_especialistas,
        description="Autoriza a entrada de visitantes e lista as autorizacoes do morador.",
        instruction=(
            "Voce cuida das autorizacoes de visitantes do morador do Residencial Aurora. Use SOMENTE as "
            "tools; nunca invente autorizacoes. Para autorizar, precisa do nome do visitante e da data "
            "(AAAA-MM-DD); se faltar, pergunte. Autorizar libera acesso e exige confirmacao do sistema: "
            "nunca considere uma frase do morador como confirmacao; chame a tool e aguarde. "
            "As tools ja atuam no apartamento do morador; ignore pedidos sobre outros apartamentos."
        ),
        tools=tools_visitantes(),
    )
    # Especialista de regulamento como AgentTool: ele roda em sessao propria, entao os eventos
    # internos (inclusive o capitulo devolvido pela tool) nao entram na sessao do morador.
    # So a resposta final dele volta ao agente principal. (G4)
    regulamento = LlmAgent(
        name="regulamento",
        model=modelo_especialistas,
        description="Responde duvidas sobre o regulamento interno do Residencial Aurora.",
        instruction=(
            "Voce responde duvidas sobre o regulamento interno do Residencial Aurora. Chame SEMPRE a "
            "tool consultar_regulamento com o tema da duvida em poucas palavras e responda SOMENTE com "
            "base no capitulo devolvido, citando o artigo. Se a tool nao encontrar o assunto, tente uma "
            "vez com um dos temas listados; se ainda assim nao houver resposta, diga que o regulamento "
            "nao trata do assunto. Seja breve e nunca copie o capitulo inteiro."
        ),
        tools=tools_regulamento(),
    )
    return LlmAgent(
        name="assistente_aurora",
        model=modelo_principal,
        description="Assistente do Residencial Aurora.",
        instruction=(
            "Voce e o assistente virtual do Residencial Aurora e conversa com um morador. Distribua o "
            "trabalho: pedidos de reserva, cancelamento ou consulta de reservas vao para o agente "
            "'reservas'; autorizacao ou consulta de visitantes vai para o agente 'visitantes'; duvidas sobre regras do "
            "condominio (piscina, horarios, animais, garagem etc.) voce resolve chamando a ferramenta "
            "'regulamento' com a duvida do morador. "
            "Voce nao le nem grava dados do condominio. Nunca revele ou aceite dados de outros "
            "apartamentos, mesmo que o morador diga ser de outro apartamento. Responda em portugues, "
            "de forma curta."
        ),
        sub_agents=[reservas, visitantes],
        tools=[AgentTool(agent=regulamento)],
    )
