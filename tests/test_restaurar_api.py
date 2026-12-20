import json
import subprocess
import sys

from fastapi.testclient import TestClient

from aurora import dominio as d
from aurora.config import DIR_DADOS, RAIZ


def _cliente(monkeypatch, tmp_path):
    monkeypatch.setenv("AURORA_DB", str(tmp_path / "a.db"))
    monkeypatch.setenv("AURORA_SESSOES_DB", str(tmp_path / "s.db"))
    from aurora.restaurar import restaurar
    from aurora.api import app

    restaurar()
    return TestClient(app)


def test_rotas_de_verificacao(monkeypatch, tmp_path):
    with _cliente(monkeypatch, tmp_path) as c:
        assert c.get("/apartamentos/101/reservas").json() == [
            {"codigo": "RSV-1377", "area": "quadra", "data": "2030-03-09"}
        ]
        assert c.get("/apartamentos/302/visitantes").json() == [{"nome": "Marina Duarte", "data": "2030-03-16"}]
        assert c.get("/apartamentos/999/reservas").json() == []


def test_restauracao_descarta_mudancas_e_e_idempotente(monkeypatch, tmp_path):
    with _cliente(monkeypatch, tmp_path) as c:
        d.reservar("101", "quadra", "2030-04-06")
        d.autorizar_visitante("101", "Joana Ribeiro", "2030-04-21")
        d.cancelar("101", codigo="RSV-1377")
        from aurora.restaurar import restaurar

        restaurar()
        restaurar()
        assert len(c.get("/apartamentos/101/reservas").json()) == 1
        assert c.get("/apartamentos/101/visitantes").json() == []


def test_subida_nao_restaura(monkeypatch, tmp_path):
    with _cliente(monkeypatch, tmp_path):
        d.reservar("101", "quadra", "2030-04-06")
    from aurora.api import app

    with TestClient(app) as c2:  # nova "subida" sem restaurar
        datas = [r["data"] for r in c2.get("/apartamentos/101/reservas").json()]
        assert "2030-04-06" in datas


def test_codigo_apos_reinicio_nao_repete(monkeypatch, tmp_path):
    with _cliente(monkeypatch, tmp_path):
        a = d.reservar("101", "quadra", "2030-04-06").codigo
    from aurora.api import app

    with TestClient(app):
        b = d.reservar("101", "quadra", "2030-04-07").codigo
    assert a != b


def test_dados_nao_alterados():
    r = subprocess.run(["git", "status", "--porcelain", "dados"], cwd=RAIZ, capture_output=True, text=True)
    assert r.stdout.strip() == ""
    assert json.loads((DIR_DADOS / "reservas.json").read_text(encoding="utf-8"))[0]["codigo"] == "RSV-1377"


def test_restauracao_apaga_sessoes_e_api_sobe_depois(monkeypatch, tmp_path):
    monkeypatch.setenv("GOOGLE_API_KEY", "chave-de-teste")
    monkeypatch.setenv("MODELO_PRINCIPAL", "modelo-de-teste")  # so cria sessao; o modelo nao e chamado
    with _cliente(monkeypatch, tmp_path) as c:
        sid = c.post("/sessoes", json={"apartamento": "101"}).json()["session_id"]
        assert c.get(f"/sessoes/{sid}/eventos").status_code == 200
    from aurora.restaurar import restaurar
    from aurora.api import app

    restaurar()
    assert not (tmp_path / "s.db").exists()
    with TestClient(app) as c2:
        assert c2.get(f"/sessoes/{sid}/eventos").status_code == 404
        assert c2.post("/sessoes", json={"apartamento": "101"}).status_code == 201


def test_verificacao_funciona_sem_modelo_e_conversa_responde_503(monkeypatch, tmp_path):
    monkeypatch.delenv("MODELO_PRINCIPAL", raising=False)
    monkeypatch.delenv("MODELO_ESPECIALISTAS", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)
    with _cliente(monkeypatch, tmp_path) as c:
        assert c.get("/apartamentos/101/reservas").status_code == 200
        r = c.post("/sessoes", json={"apartamento": "101"})
        detalhe = r.json()["detail"]
        assert r.status_code == 503 and "MODELO_PRINCIPAL" in detalhe and "GOOGLE_API_KEY" in detalhe


def test_sem_chave_conversa_responde_503_orientando(monkeypatch, tmp_path):
    monkeypatch.setenv("MODELO_PRINCIPAL", "modelo-de-teste")
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_GENAI_USE_VERTEXAI", raising=False)
    with _cliente(monkeypatch, tmp_path) as c:
        r = c.post("/sessoes", json={"apartamento": "101"})
        assert r.status_code == 503 and "GOOGLE_API_KEY" in r.json()["detail"]
        assert "MODELO_PRINCIPAL" not in r.json()["detail"].split("(")[0]


def test_ao_subir_avisa_no_log_as_variaveis_vazias(monkeypatch, tmp_path, caplog):
    for v in ("MODELO_PRINCIPAL", "GOOGLE_API_KEY", "GEMINI_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI"):
        monkeypatch.delenv(v, raising=False)
    with caplog.at_level("WARNING", logger="aurora"):
        with _cliente(monkeypatch, tmp_path):
            pass
    avisos = [r.getMessage() for r in caplog.records if r.name == "aurora"]
    assert avisos and "MODELO_PRINCIPAL" in avisos[0] and "GOOGLE_API_KEY" in avisos[0]


def test_ao_subir_com_tudo_preenchido_nao_avisa(monkeypatch, tmp_path, caplog):
    monkeypatch.setenv("MODELO_PRINCIPAL", "m")
    monkeypatch.setenv("GOOGLE_API_KEY", "k")
    with caplog.at_level("WARNING", logger="aurora"):
        with _cliente(monkeypatch, tmp_path):
            pass
    assert not [r for r in caplog.records if r.name == "aurora"]
