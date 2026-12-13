from datetime import date
from unittest.mock import MagicMock, patch

import pytest

from radar import config, pipeline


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


def test_execucao_anterior_muito_antiga_e_limitada_pela_janela_maxima():
    """Runner fora do ar por meses nao pode tentar extrair o periodo inteiro de uma vez
    (achado da revisao final: sem teto, o proximo /run nunca completa e nunca avanca o watermark)."""
    resultado = pipeline.calcular_intervalo_incremental(
        ultima_data_fim=date(2026, 8, 1), hoje=date(2026, 12, 3)
    )
    assert resultado == (date(2026, 11, 3), date(2026, 12, 3))


@patch("radar.pipeline.executar_ia")
@patch("radar.pipeline.load.registrar_execucao")
@patch("radar.pipeline.reprocessar")
@patch("radar.pipeline.extrair")
@patch("radar.pipeline.load.ultima_execucao_sucesso")
def test_executar_incremental_usa_janela_calculada_e_registra_sucesso(
    mock_ultima, mock_extrair, mock_reprocessar, mock_registrar, mock_executar_ia
):
    mock_ultima.return_value = date(2026, 12, 1)
    mock_reprocessar.return_value = {"proposicoes": {"linhas_carregadas": 3}}
    mock_executar_ia.return_value = {"processadas": 0, "erros": 0, "custo_usd": 0.0}
    engine = MagicMock()

    resumo = pipeline.executar_incremental(engine, hoje=date(2026, 12, 3))

    mock_extrair.assert_called_once()
    args, _ = mock_extrair.call_args
    assert args[1:] == (date(2026, 11, 29), date(2026, 12, 3))
    mock_reprocessar.assert_called_once_with(engine)
    esperado = {
        "proposicoes": {"linhas_carregadas": 3},
        "ia": {"processadas": 0, "erros": 0, "custo_usd": 0.0},
    }
    mock_registrar.assert_called_once_with(
        engine, status="sucesso", data_inicio=date(2026, 11, 29),
        data_fim=date(2026, 12, 3), detalhes=esperado
    )
    assert resumo == esperado


@patch("radar.pipeline.load.registrar_execucao")
@patch("radar.pipeline.reprocessar")
@patch("radar.pipeline.extrair")
@patch("radar.pipeline.load.ultima_execucao_sucesso")
def test_executar_incremental_registra_erro_e_propaga(
    mock_ultima, mock_extrair, mock_reprocessar, mock_registrar
):
    """Achado da revisao final: uma falha que nao fica em nenhum lugar (nem log, nem banco)
    deixa a execucao noturna sem rastro. Registra status='erro' (ultima_execucao_sucesso
    so olha status='sucesso', entao isso nao afeta o watermark) e repropaga a excecao."""
    mock_ultima.return_value = None
    mock_reprocessar.side_effect = RuntimeError("supabase fora do ar")
    engine = MagicMock()

    with pytest.raises(RuntimeError):
        pipeline.executar_incremental(engine, hoje=date(2026, 12, 3))

    mock_registrar.assert_called_once_with(
        engine, status="erro", data_inicio=date(2026, 11, 26),
        data_fim=date(2026, 12, 3), detalhes={"erro": "supabase fora do ar"}
    )


@patch("radar.pipeline.load.registrar_execucao")
@patch("radar.pipeline.reprocessar")
@patch("radar.pipeline.extrair")
@patch("radar.pipeline.load.ultima_execucao_sucesso")
def test_executar_incremental_quando_registrar_erro_tambem_falha_propaga_o_erro_original(
    mock_ultima, mock_extrair, mock_reprocessar, mock_registrar
):
    """Um banco fora do ar nao pode mascarar o erro original (RuntimeError) com um erro
    diferente do proprio registrar_execucao."""
    mock_ultima.return_value = None
    mock_reprocessar.side_effect = RuntimeError("supabase fora do ar")
    mock_registrar.side_effect = RuntimeError("tambem sem conexao com o banco")
    engine = MagicMock()

    with pytest.raises(RuntimeError, match="supabase fora do ar"):
        pipeline.executar_incremental(engine, hoje=date(2026, 12, 3))


@patch("radar.pipeline.executar_ia")
@patch("radar.pipeline.load.registrar_execucao")
@patch("radar.pipeline.reprocessar")
@patch("radar.pipeline.extrair")
@patch("radar.pipeline.load.ultima_execucao_sucesso")
def test_executar_incremental_tambem_roda_a_classificacao_de_ia(
    mock_ultima, mock_extrair, mock_reprocessar, mock_registrar, mock_executar_ia
):
    """SPEC.md descreve o fluxo como extract -> transform/validate -> load -> enrich_ia,
    mas o /run do runner so chamava executar_incremental sem a etapa de IA — o alerta do
    Telegram (que filtra por ia_processado_em de ontem) nunca teria o que mandar."""
    mock_ultima.return_value = date(2026, 12, 1)
    mock_reprocessar.return_value = {"proposicoes": {"linhas_carregadas": 3}}
    mock_executar_ia.return_value = {"processadas": 2, "erros": 0, "custo_usd": 0.001}
    engine = MagicMock()

    resumo = pipeline.executar_incremental(engine, hoje=date(2026, 12, 3))

    mock_executar_ia.assert_called_once_with(engine, config.IA_MAX_PROPOSICOES)
    esperado = {
        "proposicoes": {"linhas_carregadas": 3},
        "ia": {"processadas": 2, "erros": 0, "custo_usd": 0.001},
    }
    assert resumo == esperado
    mock_registrar.assert_called_once_with(
        engine, status="sucesso", data_inicio=date(2026, 11, 29),
        data_fim=date(2026, 12, 3), detalhes=esperado,
    )
