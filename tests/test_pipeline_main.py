from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from radar import pipeline


@patch("radar.pipeline.load.registrar_execucao")
@patch("radar.pipeline.reprocessar")
@patch("radar.pipeline.extrair")
@patch("radar.pipeline.load.criar_engine")
@patch("radar.pipeline.date")
def test_main_com_dias_extrai_e_registra_a_janela_real(
    mock_date, mock_criar_engine, mock_extrair, mock_reprocessar, mock_registrar, monkeypatch
):
    mock_date.today.return_value = date(2026, 12, 3)
    mock_date.fromisoformat = date.fromisoformat
    mock_reprocessar.return_value = {"proposicoes": {"linhas_carregadas": 1}}
    monkeypatch.setattr("sys.argv", ["pipeline", "--dias", "7"])

    pipeline.main()

    mock_extrair.assert_called_once()
    args, _ = mock_extrair.call_args
    assert args[1:] == (date(2026, 11, 26), date(2026, 12, 3))
    mock_registrar.assert_called_once_with(
        mock_criar_engine.return_value, status="sucesso",
        data_inicio=date(2026, 11, 26), data_fim=date(2026, 12, 3),
        detalhes={"proposicoes": {"linhas_carregadas": 1}},
    )


@patch("radar.pipeline.load.registrar_execucao")
@patch("radar.pipeline.reprocessar")
@patch("radar.pipeline.extrair")
@patch("radar.pipeline.load.criar_engine")
def test_main_com_inicio_e_fim_registra_as_datas_informadas_e_nao_hoje(
    mock_criar_engine, mock_extrair, mock_reprocessar, mock_registrar, monkeypatch
):
    """Achado da revisao final: um backfill com --inicio/--fim registrava data_fim=hoje em
    vez da data real, o que agora corrompe o watermark que executar_incremental le."""
    mock_reprocessar.return_value = {"proposicoes": {"linhas_carregadas": 2}}
    monkeypatch.setattr(
        "sys.argv", ["pipeline", "--inicio", "2026-01-01", "--fim", "2026-03-01"]
    )

    pipeline.main()

    mock_extrair.assert_called_once()
    args, _ = mock_extrair.call_args
    assert args[1:] == (date(2026, 1, 1), date(2026, 3, 1))
    mock_registrar.assert_called_once_with(
        mock_criar_engine.return_value, status="sucesso",
        data_inicio=date(2026, 1, 1), data_fim=date(2026, 3, 1),
        detalhes={"proposicoes": {"linhas_carregadas": 2}},
    )


@patch("radar.pipeline.load.registrar_execucao")
@patch("radar.pipeline.reprocessar")
@patch("radar.pipeline.load.criar_engine")
def test_main_com_reprocessar_nao_chama_extrair(
    mock_criar_engine, mock_reprocessar, mock_registrar, monkeypatch
):
    mock_reprocessar.return_value = {"proposicoes": {"linhas_carregadas": 5}}
    monkeypatch.setattr("sys.argv", ["pipeline", "--reprocessar"])

    pipeline.main()

    mock_reprocessar.assert_called_once_with(mock_criar_engine.return_value)
    mock_registrar.assert_called_once()


@patch("radar.pipeline.executar_incremental")
@patch("radar.pipeline.load.criar_engine")
def test_main_com_incremental_chama_executar_incremental_e_nao_registra_de_novo(
    mock_criar_engine, mock_executar_incremental, monkeypatch
):
    """executar_incremental ja registra a propria execucao (Task 3); main() nao pode
    duplicar esse registro."""
    mock_executar_incremental.return_value = {"proposicoes": {"linhas_carregadas": 4}}
    monkeypatch.setattr("sys.argv", ["pipeline", "--incremental"])

    pipeline.main()

    mock_executar_incremental.assert_called_once_with(mock_criar_engine.return_value)


@patch("radar.pipeline.executar_ia")
@patch("radar.pipeline.load.criar_engine")
def test_main_com_so_ia_chama_executar_ia_com_o_limite_informado(
    mock_criar_engine, mock_executar_ia, monkeypatch
):
    monkeypatch.setattr("sys.argv", ["pipeline", "--so-ia", "--limite", "10"])

    pipeline.main()

    mock_executar_ia.assert_called_once_with(mock_criar_engine.return_value, 10)


@patch("radar.pipeline.load.criar_engine")
def test_main_sem_nenhuma_flag_sai_com_erro(mock_criar_engine, monkeypatch):
    monkeypatch.setattr("sys.argv", ["pipeline"])

    with pytest.raises(SystemExit):
        pipeline.main()
