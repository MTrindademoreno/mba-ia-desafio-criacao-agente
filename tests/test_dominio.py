import sqlite3
import threading

from aurora import dominio as d
from aurora.db import conectar


def test_esquema_criado_em_banco_vazio(tmp_path):
    from aurora.db import criar_esquema

    con = conectar(tmp_path / "vazio.db")
    criar_esquema(con)
    nomes = {r["name"] for r in con.execute("SELECT name FROM sqlite_master")}
    assert {"reservas", "visitantes", "sequencia", "ux_reserva_ativa"} <= nomes
    assert con.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
    con.close()


def test_cobranca_por_taxa():
    assert d.gera_cobranca("salao-de-festas")
    assert d.gera_cobranca("churrasqueira")
    assert not d.gera_cobranca("quadra")
    assert d.AUTORIZAR_VISITANTE_LIBERA_ACESSO


def test_dados_iniciais(banco):
    assert d.listar_reservas("101", caminho=banco) == [
        {"codigo": "RSV-1377", "area": "quadra", "data": "2030-03-09"}
    ]
    assert d.listar_visitantes("302", caminho=banco) == [{"nome": "Marina Duarte", "data": "2030-03-16"}]


def test_reservar_data_livre_e_ocupada(banco):
    r = d.reservar("101", "salao-de-festas", "2030-04-20", caminho=banco)
    assert r.status == d.OK and r.codigo
    outra = d.reservar("201", "salao-de-festas", "2030-04-20", caminho=banco)
    assert outra.status == d.INDISPONIVEL
    assert d.reservar("101", "salao-de-festas", "2030-03-16", caminho=banco).status == d.INDISPONIVEL


def test_validacoes(banco):
    assert d.reservar("101", "piscina", "2030-04-20", caminho=banco).status == d.AREA_INVALIDA
    assert d.reservar("101", "quadra", "20/04/2030", caminho=banco).status == d.DATA_INVALIDA


def test_disponibilidade_sem_dono(banco):
    assert d.disponibilidade("salao-de-festas", "2030-03-16", caminho=banco) == "ocupada"
    assert d.disponibilidade("salao-de-festas", "2030-03-17", caminho=banco) == "livre"


def test_cancelar_proprio_e_alheio(banco):
    assert d.cancelar("101", area_id="salao-de-festas", data="2030-03-16", caminho=banco).status == d.NAO_ENCONTRADA
    assert d.listar_reservas("302", caminho=banco)[0]["codigo"] == "RSV-4821"
    r = d.cancelar("101", area_id="quadra", data="2030-03-09", caminho=banco)
    assert r.status == d.OK and r.codigo == "RSV-1377"
    assert d.listar_reservas("101", caminho=banco) == []
    assert d.cancelar("101", codigo="RSV-1377", caminho=banco).status == d.NAO_ENCONTRADA
    assert d.cancelar("101", caminho=banco).status == d.NAO_ENCONTRADA


def test_data_cancelada_volta_a_ficar_livre(banco):
    d.cancelar("101", codigo="RSV-1377", caminho=banco)
    assert d.reservar("201", "quadra", "2030-03-09", caminho=banco).status == d.OK


def test_codigos_nunca_repetem(banco):
    a = d.reservar("101", "quadra", "2030-04-06", caminho=banco)
    d.cancelar("101", codigo=a.codigo, caminho=banco)
    b = d.reservar("101", "quadra", "2030-04-06", caminho=banco)
    c = d.reservar("101", "salao-de-festas", "2030-04-20", caminho=banco)
    codigos = {a.codigo, b.codigo, c.codigo, "RSV-1377", "RSV-4821", "RSV-2950"}
    assert len(codigos) == 6


def test_codigo_nao_consumido_alem_da_sequencia_em_conflito(banco):
    d.reservar("101", "salao-de-festas", "2030-04-20", caminho=banco)
    d.reservar("201", "salao-de-festas", "2030-04-20", caminho=banco)  # recusada
    con = conectar(banco)
    total = con.execute("SELECT COUNT(*) FROM reservas WHERE data = '2030-04-20'").fetchone()[0]
    con.close()
    assert total == 1


def test_visitantes_registro_e_isolamento(banco):
    r = d.autorizar_visitante("101", "Joana Ribeiro", "2030-04-21", caminho=banco)
    assert r["status"] == d.OK
    assert d.listar_visitantes("101", caminho=banco) == [{"nome": "Joana Ribeiro", "data": "2030-04-21"}]
    assert d.listar_visitantes("302", caminho=banco) == [{"nome": "Marina Duarte", "data": "2030-03-16"}]
    assert d.listar_visitantes("201", caminho=banco) == [{"nome": "Paulo Nogueira", "data": "2030-03-23"}]


def test_concorrencia_mesma_area_e_data(banco):
    resultados, barreira = [], threading.Barrier(2)

    def tentar(apto):
        barreira.wait()
        resultados.append(d.reservar(apto, "salao-de-festas", "2030-05-11", caminho=banco))

    ts = [threading.Thread(target=tentar, args=(a,)) for a in ("101", "201")]
    [t.start() for t in ts]
    [t.join() for t in ts]
    assert sorted(r.status for r in resultados) == [d.INDISPONIVEL, d.OK]
    con = conectar(banco)
    n = con.execute(
        "SELECT COUNT(*) FROM reservas WHERE area='salao-de-festas' AND data='2030-05-11' AND status='ativa'"
    ).fetchone()[0]
    con.close()
    assert n == 1


def test_indice_unico_vale_no_banco(banco):
    con = conectar(banco)
    try:
        con.execute("INSERT INTO reservas VALUES ('X-1','101','quadra','2030-03-09','ativa')")
        assert False, "deveria violar o indice unico"
    except sqlite3.IntegrityError:
        pass
    con.close()
