"""Caminhos e configuracao do armazenamento."""
import os
from pathlib import Path

from dotenv import load_dotenv

RAIZ = Path(__file__).resolve().parent.parent
DIR_DADOS = RAIZ / "dados"

load_dotenv(RAIZ / ".env")  # chave do Gemini e nomes de modelo; .env fica fora do Git


def caminho_banco() -> Path:
    """Banco do dominio (reservas e visitantes). Sobrescrevivel por AURORA_DB."""
    return Path(os.environ.get("AURORA_DB", RAIZ / "estado" / "aurora.db"))


def caminho_sessoes() -> Path:
    """Banco de sessoes do ADK. Sobrescrevivel por AURORA_SESSOES_DB."""
    return Path(os.environ.get("AURORA_SESSOES_DB", RAIZ / "estado" / "sessoes.db"))
