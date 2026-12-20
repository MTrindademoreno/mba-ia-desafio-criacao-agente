import pytest

from aurora import regulamento as r
from aurora.config import DIR_DADOS


def test_divide_em_14_capitulos():
    caps = r.capitulos()
    assert len(caps) == 14
    assert caps[3]["titulo"] == "Piscina"


@pytest.mark.parametrize(
    "assunto,titulo",
    [
        ("piscina", "Piscina"),
        ("Até que horas a piscina funciona aos domingos?", "Piscina"),
        ("posso ter cachorro?", "Animais de estimação"),
        ("barulho depois das 22h", "Silêncio e boa convivência"),
        ("vaga na garagem para moto", "Garagem e veículos"),
        ("quando é a coleta de lixo", "Coleta de lixo e reciclagem"),
        ("reforma no apartamento", "Obras e reformas"),
        ("mudança de caminhão", "Mudanças"),
        ("multa por infração", "Infrações e penalidades"),
        ("horário da academia", "Academia, brinquedoteca e playground"),
        ("regras da churrasqueira", "Salão de festas, churrasqueira e quadra"),
        ("entrada de visitante na portaria", "Portaria e segurança"),
    ],
)
def test_escolhe_o_capitulo_do_assunto(assunto, titulo):
    out = r.consultar(assunto)
    assert out["status"] == "ok" and out["capitulo"] == titulo


def test_piscina_devolve_so_o_capitulo_iv():
    out = r.consultar("piscina")
    assert "domingos e feriados, a piscina funciona das 9h às 20h" in out["texto"]
    outros = [c for c in r.capitulos() if c["titulo"] != "Piscina"]
    for c in outros:
        assert c["texto"][:200] not in out["texto"]
    assert len(out["texto"]) < len((DIR_DADOS / "regulamento.md").read_text(encoding="utf-8")) / 4


def test_assunto_desconhecido_nao_devolve_texto():
    out = r.consultar("criptomoedas")
    assert out["status"] == "nao_encontrado"
    assert "texto" not in out and len(out["capitulos"]) == 14


def test_agente_principal_sem_regulamento_nas_instrucoes():
    from aurora.agentes import construir_agentes
    from tests.fakes import ModeloRoteirizado

    m = ModeloRoteirizado()
    raiz = construir_agentes(m, m)
    corpo = (DIR_DADOS / "regulamento.md").read_text(encoding="utf-8")
    instr = raiz.instruction
    assert len(instr) < 2000
    for linha in (l for l in corpo.splitlines() if len(l) > 60):
        assert linha not in instr
    nomes = {t.name for t in raiz.tools}
    assert "regulamento" in nomes  # AgentTool
    assert {a.name for a in raiz.sub_agents} == {"reservas", "visitantes"}
