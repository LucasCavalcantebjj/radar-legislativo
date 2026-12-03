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
