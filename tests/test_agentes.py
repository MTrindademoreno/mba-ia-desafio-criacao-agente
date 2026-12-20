import pytest
from google.adk.models.google_llm import Gemini

from aurora import agentes


@pytest.fixture(autouse=True)
def _sem_modelos(monkeypatch):
    for v in ("MODELO_PRINCIPAL", "MODELO_ESPECIALISTAS", "RETENTATIVA_COM_ESPERA",
              "GOOGLE_API_KEY", "GEMINI_API_KEY", "GOOGLE_GENAI_USE_VERTEXAI"):
        monkeypatch.delenv(v, raising=False)


def test_modelo_vem_de_modelo_principal(monkeypatch):
    monkeypatch.setenv("MODELO_PRINCIPAL", "modelo-a")
    assert agentes._modelo("MODELO_PRINCIPAL") == "modelo-a"


def test_especialistas_usam_a_propria_variavel_ou_caem_no_principal(monkeypatch):
    monkeypatch.setenv("MODELO_PRINCIPAL", "modelo-a")
    assert agentes._modelo("MODELO_ESPECIALISTAS") == "modelo-a"
    monkeypatch.setenv("MODELO_ESPECIALISTAS", "modelo-b")
    assert agentes._modelo("MODELO_ESPECIALISTAS") == "modelo-b"


def test_sem_modelo_configurado_erro_claro():
    with pytest.raises(agentes.ModeloNaoConfigurado, match="MODELO_PRINCIPAL"):
        agentes._modelo("MODELO_PRINCIPAL")


def test_retentativa_desligada_por_padrao(monkeypatch):
    monkeypatch.setenv("MODELO_PRINCIPAL", "modelo-a")
    assert agentes._modelo("MODELO_PRINCIPAL") == "modelo-a"


def test_retentativa_ligada_usa_gemini_com_retry(monkeypatch):
    monkeypatch.setenv("MODELO_PRINCIPAL", "modelo-a")
    monkeypatch.setenv("RETENTATIVA_COM_ESPERA", "true")
    m = agentes._modelo("MODELO_PRINCIPAL")
    assert isinstance(m, Gemini) and m.retry_options.attempts == 6 and m.model == "modelo-a"


def test_cada_agente_usa_a_variavel_do_seu_nivel(monkeypatch):
    monkeypatch.setenv("MODELO_PRINCIPAL", "modelo-principal")
    monkeypatch.setenv("MODELO_ESPECIALISTAS", "modelo-especialistas")
    monkeypatch.setenv("GOOGLE_API_KEY", "chave-de-teste")
    raiz = agentes.construir_agentes()
    assert raiz.model == "modelo-principal"
    por_nome = {a.name: a for a in raiz.sub_agents}
    por_nome["regulamento"] = next(t for t in raiz.tools if t.name == "regulamento").agent
    assert set(por_nome) == {"reservas", "visitantes", "regulamento"}
    assert {a.model for a in por_nome.values()} == {"modelo-especialistas"}


def test_sem_variavel_dos_especialistas_eles_usam_a_do_principal(monkeypatch):
    monkeypatch.setenv("MODELO_PRINCIPAL", "modelo-principal")
    monkeypatch.setenv("MODELO_ESPECIALISTAS", "")
    monkeypatch.setenv("GOOGLE_API_KEY", "chave-de-teste")
    raiz = agentes.construir_agentes()
    assert {a.model for a in raiz.sub_agents} == {"modelo-principal"}


def test_sem_chave_o_ambiente_acusa_google_api_key(monkeypatch):
    monkeypatch.setenv("MODELO_PRINCIPAL", "modelo-a")
    assert agentes.variaveis_faltando() == ["GOOGLE_API_KEY"]
    with pytest.raises(agentes.ModeloNaoConfigurado, match="GOOGLE_API_KEY"):
        agentes.construir_agentes()


def test_ambiente_lista_tudo_que_falta(monkeypatch):
    assert agentes.variaveis_faltando() == ["MODELO_PRINCIPAL", "GOOGLE_API_KEY"]
    with pytest.raises(agentes.ModeloNaoConfigurado) as erro:
        agentes.verificar_ambiente()
    assert "MODELO_PRINCIPAL" in str(erro.value) and "GOOGLE_API_KEY" in str(erro.value)


def test_chave_vazia_conta_como_ausente_e_gemini_api_key_vale(monkeypatch):
    monkeypatch.setenv("MODELO_PRINCIPAL", "modelo-a")
    monkeypatch.setenv("GOOGLE_API_KEY", "  ")
    assert agentes.variaveis_faltando() == ["GOOGLE_API_KEY"]
    monkeypatch.setenv("GEMINI_API_KEY", "chave")
    assert agentes.variaveis_faltando() == []


def test_no_modo_vertex_a_chave_nao_e_exigida(monkeypatch):
    monkeypatch.setenv("MODELO_PRINCIPAL", "modelo-a")
    monkeypatch.setenv("GOOGLE_GENAI_USE_VERTEXAI", "TRUE")
    assert agentes.variaveis_faltando() == []


def test_modelos_injetados_dispensam_o_ambiente():
    from tests.fakes import ModeloRoteirizado  # noqa: F401  (so confirma que o fake existe)
    assert agentes.construir_agentes(modelo_principal="a", modelo_especialistas="b").model == "a"
