import json
from datetime import date
from unittest.mock import MagicMock, patch

from radar import extract


@patch("radar.extract.api_client.get_all")
def test_extrair_partidos_grava_json_no_caminho_esperado(mock_get_all, tmp_path):
    mock_get_all.return_value = [{"id": 1, "sigla": "AVANTE"}]

    caminho = extract.extrair_partidos(
        MagicMock(), execucao_id="exec1", data_referencia=date(2026, 11, 29), dir_raw=tmp_path
    )

    assert caminho == tmp_path / "partidos" / "2026-11-29" / "exec1" / "pagina_0001.json"
    assert json.loads(caminho.read_text(encoding="utf-8")) == [{"id": 1, "sigla": "AVANTE"}]
    mock_get_all.assert_called_once_with(mock_get_all.call_args.args[0], "partidos")


@patch("radar.extract.api_client.get_all")
def test_extrair_deputados_usa_idlegislatura_57_por_padrao(mock_get_all, tmp_path):
    mock_get_all.return_value = [{"id": 220593, "nome": "Abilio Brunini"}]

    caminho = extract.extrair_deputados(
        MagicMock(), execucao_id="exec1", data_referencia=date(2026, 11, 29), dir_raw=tmp_path
    )

    assert caminho.exists()
    mock_get_all.assert_called_once_with(mock_get_all.call_args.args[0], "deputados", {"idLegislatura": 57})


@patch("radar.extract.api_client.get_all")
def test_extrair_proposicoes_envia_o_periodo_e_grava_na_data_fim(mock_get_all, tmp_path):
    mock_get_all.return_value = [{"id": 2656716}]

    caminho = extract.extrair_proposicoes(
        MagicMock(),
        execucao_id="exec1",
        data_inicio=date(2026, 11, 22),
        data_fim=date(2026, 11, 29),
        dir_raw=tmp_path,
    )

    assert caminho == tmp_path / "proposicoes" / "2026-11-29" / "exec1" / "pagina_0001.json"
    mock_get_all.assert_called_once_with(
        mock_get_all.call_args.args[0],
        "proposicoes",
        {"dataApresentacaoInicio": "2026-11-22", "dataApresentacaoFim": "2026-11-29"},
    )


@patch("radar.extract.api_client.get_all")
def test_extrair_votacoes_faz_uma_chamada_quando_periodo_cabe_em_3_meses(mock_get_all, tmp_path):
    mock_get_all.return_value = [{"id": "123-1"}]

    extract.extrair_votacoes(
        MagicMock(),
        execucao_id="exec1",
        data_inicio=date(2026, 11, 1),
        data_fim=date(2026, 11, 29),
        dir_raw=tmp_path,
    )

    assert mock_get_all.call_count == 1
    _, _, params = mock_get_all.call_args.args
    assert params == {"dataInicio": "2026-11-01", "dataFim": "2026-11-29"}


@patch("radar.extract.api_client.get_all")
def test_extrair_votacoes_quebra_periodo_maior_que_3_meses_em_janelas(mock_get_all, tmp_path):
    mock_get_all.side_effect = [[{"id": "a"}], [{"id": "b"}]]

    caminho = extract.extrair_votacoes(
        MagicMock(),
        execucao_id="exec1",
        data_inicio=date(2026, 1, 1),
        data_fim=date(2026, 6, 15),
        dir_raw=tmp_path,
    )

    assert mock_get_all.call_count == 2
    janela_1 = mock_get_all.call_args_list[0].args[2]
    janela_2 = mock_get_all.call_args_list[1].args[2]
    assert janela_1 == {"dataInicio": "2026-01-01", "dataFim": "2026-03-31"}
    assert janela_2 == {"dataInicio": "2026-04-01", "dataFim": "2026-06-15"}
    assert json.loads(caminho.read_text(encoding="utf-8")) == [{"id": "a"}, {"id": "b"}]
