"""API FastAPI: rotas de verificacao (sem modelo) e rotas de conversa."""
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from . import dominio
from .agentes import ModeloNaoConfigurado, variaveis_faltando
from .db import iniciar_banco
from .servico import ConfirmacaoInvalida, ModeloIndisponivel, Servico, SessaoInexistente


log = logging.getLogger("aurora")


class SessaoIn(BaseModel):
    apartamento: str | int


class MensagemIn(BaseModel):
    texto: str


class ConfirmacaoIn(BaseModel):
    id: str
    confirmado: bool


def criar_app(raiz=None) -> FastAPI:
    """`raiz` permite injetar o agente principal (testes com modelo roteirizado)."""

    @asynccontextmanager
    async def lifespan(app: FastAPI):
        iniciar_banco()  # esquema; carga inicial so se o banco nao existe. Nunca restaura.
        # O servico de conversa e criado na primeira conversa (ver `obter_servico`): as rotas de
        # verificacao funcionam mesmo sem modelo configurado.
        app.state.servico = None
        if raiz is None and (faltando := variaveis_faltando()):
            log.warning(
                "Variaveis obrigatorias vazias no .env: %s. As rotas de conversa responderao 503 "
                "ate que sejam preenchidas; as de verificacao seguem funcionando.", ", ".join(faltando),
            )
        yield

    app = FastAPI(title="Residencial Aurora", lifespan=lifespan)

    def obter_servico() -> Servico:
        if app.state.servico is None:
            try:
                app.state.servico = Servico(raiz)
            except ModeloNaoConfigurado as erro:
                raise HTTPException(503, str(erro))
        return app.state.servico

    # --- verificacao: leem os dados direto, sem modelo -------------------
    @app.get("/apartamentos/{apto}/reservas")
    def reservas_do_apartamento(apto: str):
        return dominio.listar_reservas(apto)

    @app.get("/apartamentos/{apto}/visitantes")
    def visitantes_do_apartamento(apto: str):
        return dominio.listar_visitantes(apto)

    # --- conversa --------------------------------------------------------
    @app.post("/sessoes", status_code=201)
    async def criar_sessao(corpo: SessaoIn):
        return {"session_id": await obter_servico().criar_sessao(str(corpo.apartamento))}

    @app.post("/sessoes/{session_id}/mensagens")
    async def enviar_mensagem(session_id: str, corpo: MensagemIn):
        try:
            return await obter_servico().enviar_mensagem(session_id, corpo.texto)
        except SessaoInexistente:
            raise HTTPException(404, "Sessao nao encontrada")
        except ModeloIndisponivel:
            raise HTTPException(503, "Modelo indisponivel no momento (limite de cota). Tente novamente em instantes.")

    @app.post("/sessoes/{session_id}/confirmacoes")
    async def responder_confirmacao(session_id: str, corpo: ConfirmacaoIn):
        try:
            return await obter_servico().responder_confirmacao(session_id, corpo.id, corpo.confirmado)
        except SessaoInexistente:
            raise HTTPException(404, "Sessao nao encontrada")
        except ConfirmacaoInvalida:
            raise HTTPException(409, "Nao ha confirmacao pendente com esse id nesta sessao")
        except ModeloIndisponivel:
            raise HTTPException(503, "Modelo indisponivel no momento (limite de cota). Tente novamente em instantes.")

    @app.get("/sessoes/{session_id}/eventos")
    async def eventos_da_sessao(session_id: str):
        try:
            return await obter_servico().eventos(session_id)
        except SessaoInexistente:
            raise HTTPException(404, "Sessao nao encontrada")

    return app


app = criar_app()
