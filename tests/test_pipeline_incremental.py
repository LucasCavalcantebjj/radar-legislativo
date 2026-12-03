from datetime import date

from radar import pipeline


def test_calcula_intervalo_com_sobreposicao_de_dois_dias():
    resultado = pipeline.calcular_intervalo_incremental(
        ultima_data_fim=date(2026, 12, 1), hoje=date(2026, 12, 3)
    )
    assert resultado == (date(2026, 11, 29), date(2026, 12, 3))


def test_sem_execucao_anterior_usa_janela_inicial_de_sete_dias():
    resultado = pipeline.calcular_intervalo_incremental(
        ultima_data_fim=None, hoje=date(2026, 12, 3)
    )
    assert resultado == (date(2026, 11, 26), date(2026, 12, 3))
