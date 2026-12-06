from datetime import date

from sqlalchemy import create_engine, text

from radar import load


def _engine_com_tabela_execucoes():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(
            text(
                "create table pipeline_execucoes ("
                "id integer primary key, status text, data_inicio text, data_fim text)"
            )
        )
    return engine


def test_retorna_a_maior_data_fim_entre_execucoes_de_sucesso():
    engine = _engine_com_tabela_execucoes()
    with engine.begin() as conn:
        conn.execute(
            text(
                "insert into pipeline_execucoes (status, data_inicio, data_fim) values "
                "('sucesso', '2026-11-01', '2026-11-10'), "
                "('erro', '2026-11-11', '2026-11-20'), "
                "('sucesso', '2026-11-21', '2026-11-25')"
            )
        )
    assert load.ultima_execucao_sucesso(engine) == date(2026, 11, 25)


def test_sem_execucoes_retorna_none():
    engine = _engine_com_tabela_execucoes()
    assert load.ultima_execucao_sucesso(engine) is None


def _engine_com_tabela_proposicoes():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(
            text(
                "create table proposicoes ("
                "id_proposicao integer primary key, sigla_tipo text, numero integer, ano integer, "
                "ementa text, data_apresentacao text, tema_ia text, relevancia_ia text, "
                "resumo_ia text, ia_modelo text, ia_processado_em text)"
            )
        )
        conn.execute(
            text(
                "insert into proposicoes (id_proposicao, sigla_tipo, numero, ano, ementa, data_apresentacao) "
                "values "
                "(1, 'PL', 10, 2026, 'ementa 1', '2026-11-01'), "
                "(2, 'PL', 11, 2026, 'ementa 2', '2026-11-02'), "
                "(3, 'REQ', 12, 2026, 'ementa 3', '2026-11-03')"
            )
        )
        conn.execute(text("update proposicoes set tema_ia = 'Saude' where id_proposicao = 2"))
    return engine


def test_selecionar_pendentes_ia_ignora_ja_classificadas_e_tipos_fora_do_filtro():
    engine = _engine_com_tabela_proposicoes()
    pendentes = load.selecionar_proposicoes_pendentes_ia(engine, tipos_relevantes=("PL", "PLP"), limite=10)
    assert [p["id_proposicao"] for p in pendentes] == [1]


def test_selecionar_pendentes_ia_respeita_o_limite():
    engine = _engine_com_tabela_proposicoes()
    with engine.begin() as conn:
        conn.execute(
            text(
                "insert into proposicoes (id_proposicao, sigla_tipo, numero, ano, ementa, data_apresentacao) "
                "values (4, 'PL', 13, 2026, 'ementa 4', '2026-11-04')"
            )
        )
    pendentes = load.selecionar_proposicoes_pendentes_ia(engine, tipos_relevantes=("PL",), limite=1)
    assert len(pendentes) == 1


def test_salvar_classificacao_ia_atualiza_apenas_a_linha_informada():
    engine = _engine_com_tabela_proposicoes()
    load.salvar_classificacao_ia(
        engine, id_proposicao=1, tema="Tecnologia, Dados e IA", relevancia="alta",
        resumo="Resumo executivo.", modelo="claude-haiku-4-5",
    )
    with engine.begin() as conn:
        linha = conn.execute(
            text("select tema_ia, relevancia_ia, resumo_ia, ia_modelo from proposicoes where id_proposicao = 1")
        ).one()
        outra = conn.execute(text("select tema_ia from proposicoes where id_proposicao = 3")).scalar()
    assert linha == ("Tecnologia, Dados e IA", "alta", "Resumo executivo.", "claude-haiku-4-5")
    assert outra is None


def _engine_com_tabela_ia_execucoes():
    engine = create_engine("sqlite:///:memory:")
    with engine.begin() as conn:
        conn.execute(
            text(
                "create table ia_execucoes (id integer primary key, modelo text, qtd_proposicoes integer, "
                "input_tokens integer, output_tokens integer, custo_usd numeric)"
            )
        )
    return engine


def test_registrar_execucao_ia_grava_uma_linha_com_os_totais():
    engine = _engine_com_tabela_ia_execucoes()
    load.registrar_execucao_ia(
        engine, modelo="claude-haiku-4-5", qtd_proposicoes=10,
        input_tokens=1200, output_tokens=600, custo_usd=0.0042,
    )
    with engine.begin() as conn:
        linha = conn.execute(
            text("select modelo, qtd_proposicoes, input_tokens, output_tokens, custo_usd from ia_execucoes")
        ).one()
    assert linha == ("claude-haiku-4-5", 10, 1200, 600, 0.0042)
