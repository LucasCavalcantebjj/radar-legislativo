from datetime import date
from unittest.mock import MagicMock, patch

import pytest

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


@patch("radar.pipeline.load.registrar_execucao")
@patch("radar.pipeline.reprocessar")
@patch("radar.pipeline.extrair")
@patch("radar.pipeline.load.ultima_execucao_sucesso")
def test_executar_incremental_usa_janela_calculada_e_registra_sucesso(
    mock_ultima, mock_extrair, mock_reprocessar, mock_registrar
):
    mock_ultima.return_value = date(2026, 12, 1)
    mock_reprocessar.return_value = {"proposicoes": {"linhas_carregadas": 3}}
    engine = MagicMock()

    resumo = pipeline.executar_incremental(engine, hoje=date(2026, 12, 3))

    mock_extrair.assert_called_once()
    args, _ = mock_extrair.call_args
    assert args[1:] == (date(2026, 11, 29), date(2026, 12, 3))
    mock_reprocessar.assert_called_once_with(engine)
    mock_registrar.assert_called_once_with(
        engine, status="sucesso", data_inicio=date(2026, 11, 29),
        data_fim=date(2026, 12, 3), detalhes={"proposicoes": {"linhas_carregadas": 3}}
    )
    assert resumo == {"proposicoes": {"linhas_carregadas": 3}}


@patch("radar.pipeline.load.registrar_execucao")
@patch("radar.pipeline.reprocessar")
@patch("radar.pipeline.extrair")
@patch("radar.pipeline.load.ultima_execucao_sucesso")
def test_executar_incremental_propaga_erro_e_nao_registra_execucao(
    mock_ultima, mock_extrair, mock_reprocessar, mock_registrar
):
    mock_ultima.return_value = None
    mock_reprocessar.side_effect = RuntimeError("supabase fora do ar")
    engine = MagicMock()

    with pytest.raises(RuntimeError):
        pipeline.executar_incremental(engine, hoje=date(2026, 12, 3))

    mock_registrar.assert_not_called()
