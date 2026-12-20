"""Consulta ao regulamento interno, por capitulo.

Garantia 4: o regulamento (~45 KB) nunca entra inteiro na conversa. A consulta
devolve UM capitulo (o do assunto perguntado) e, quando nao acha, so a lista de
titulos, nunca texto de capitulos.
"""
import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from .config import DIR_DADOS

ARQUIVO = DIR_DADOS / "regulamento.md"

# Palavras-chave extras por numero de capitulo, alem das palavras do titulo.
PALAVRAS_EXTRAS = {
    1: "regulamento aplicacao vigencia objetivo finalidade",
    2: "direito dever morador moradores inquilino locatario proprietario obrigacao",
    3: "barulho ruido som musica vizinho vizinhanca",
    4: "piscina deck nadar banho natacao",
    5: "academia musculacao brinquedoteca playground crianca parquinho ginastica",
    6: "salao festas churrasqueira quadra reserva reservar taxa area comum esporte",
    7: "portaria visitante visitantes entrada entregador encomenda porteiro acesso seguranca camera",
    8: "animal animais pet cachorro gato cao estimacao",
    9: "mudanca mudancas caminhao mudar",
    10: "obra obras reforma reformas pedreiro construcao",
    11: "garagem vaga carro moto veiculo veiculos estacionamento bicicleta",
    12: "lixo coleta reciclagem residuo residuos entulho",
    13: "multa multas infracao infracoes penalidade penalidades advertencia punicao",
    14: "omissao alteracao assembleia vigor revogacao",
}


def _normalizar(texto: str) -> str:
    sem_acento = unicodedata.normalize("NFKD", texto).encode("ascii", "ignore").decode()
    return sem_acento.lower()


def _radicais(texto: str) -> set[str]:
    """Palavras de 3+ letras reduzidas a 5 letras, para casar plural e singular."""
    return {p[:5] for p in re.findall(r"[a-z0-9]+", _normalizar(texto)) if len(p) > 2}


@lru_cache(maxsize=1)
def capitulos(caminho: Path = ARQUIVO) -> tuple[dict, ...]:
    """Divide o arquivo pelos cabecalhos `## Capitulo ...`."""
    texto = Path(caminho).read_text(encoding="utf-8")
    partes = re.split(r"(?m)^## (?=Cap[ií]tulo)", texto)[1:]
    resultado = []
    for i, parte in enumerate(partes, start=1):
        titulo_linha, _, corpo = parte.partition("\n")
        titulo = titulo_linha.split(":", 1)[-1].strip()
        resultado.append(
            {
                "numero": i,
                "titulo": titulo,
                "cabecalho": f"Capítulo {titulo_linha.strip()}".replace("Capítulo Capítulo", "Capítulo"),
                "texto": ("## " + titulo_linha.strip() + "\n" + corpo).strip(),
                "chaves": _radicais(titulo + " " + PALAVRAS_EXTRAS.get(i, "")),
            }
        )
    return tuple(resultado)


def consultar(assunto: str) -> dict:
    """Devolve o capitulo do assunto, ou so a lista de titulos se nao houver correspondencia."""
    pedido = _radicais(assunto)
    melhor, pontos = None, 0
    for cap in capitulos():
        p = len(pedido & cap["chaves"])
        if p > pontos:
            melhor, pontos = cap, p
    if melhor is None:
        return {
            "status": "nao_encontrado",
            "mensagem": "Nenhum capitulo corresponde ao assunto. Tente de novo com um destes temas.",
            "capitulos": [c["titulo"] for c in capitulos()],
        }
    return {
        "status": "ok",
        "capitulo": melhor["titulo"],
        "texto": melhor["texto"],
    }
