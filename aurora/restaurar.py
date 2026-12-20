"""Restaura reservas e visitantes ao estado de dados/.

Uso: uv run python -m aurora.restaurar
Recria o banco do dominio do zero e apaga o banco de sessoes. Nao altera os arquivos de dados/.
"""
from .config import caminho_banco, caminho_sessoes
from .db import conectar, criar_esquema, carregar_dados_iniciais


def restaurar() -> None:
    caminho = caminho_banco()
    # Apaga tambem as sessoes: elas referenciariam reservas que deixam de existir.
    for base in (caminho, caminho_sessoes()):
        for sufixo in ("", "-wal", "-shm"):
            arq = base.with_name(base.name + sufixo)
            if arq.exists():
                arq.unlink()
    con = conectar(caminho)
    try:
        criar_esquema(con)
        carregar_dados_iniciais(con)
    finally:
        con.close()


if __name__ == "__main__":
    restaurar()
    print(f"Dados restaurados em {caminho_banco()}")
