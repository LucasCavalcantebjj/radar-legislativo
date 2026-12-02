import json
from datetime import date
from unittest.mock import MagicMock, patch

import requests

from radar import pipeline


def _resposta_404():
    resposta = MagicMock()
    resposta.status_code = 404
    return resposta


@patch("radar.pipeline.extract.extrair_despesas")
@patch("radar.pipeline.extract.extrair_votos")
@patch("radar.pipeline.extract.extrair_proposicao_temas")
@patch("radar.pipeline.extract.extrair_proposicao_autores")
@patch("radar.pipeline.extract.extrair_proposicao_detalhe")
@patch("radar.pipeline.extract.filtrar_tipos_relevantes")
@patch("radar.pipeline.extract.extrair_votacoes")
@patch("radar.pipeline.extract.extrair_proposicoes")
@patch("radar.pipeline.extract.extrair_deputados")
@patch("radar.pipeline.extract.extrair_partidos")
@patch("radar.pipeline.api_client.criar_sessao")
def test_extrair_continua_apos_404_em_um_item(
    mock_sessao, mock_partidos, mock_deputados, mock_proposicoes, mock_votacoes,
    mock_filtrar, mock_detalhe, mock_autores, mock_temas, mock_votos, mock_despesas, tmp_path
):
    """Uma votacao com /votos retornando 404 (dado malformado da API) nao pode abortar
    o resto da extracao: confirmado em produção durante a extracao de 30 dias."""
    caminho_deputados = tmp_path / "deputados.json"
    caminho_deputados.write_text(json.dumps([{"id": 1}, {"id": 2}]))
    mock_deputados.return_value = caminho_deputados

    caminho_proposicoes = tmp_path / "proposicoes.json"
    caminho_proposicoes.write_text(json.dumps([]))
    mock_proposicoes.return_value = caminho_proposicoes
    mock_filtrar.return_value = []

    caminho_votacoes = tmp_path / "votacoes.json"
    caminho_votacoes.write_text(json.dumps([{"id": "a"}, {"id": "b"}]))
    mock_votacoes.return_value = caminho_votacoes

    mock_votos.side_effect = [requests.exceptions.HTTPError(response=_resposta_404()), None]

    pipeline.extrair("exec1", date(2026, 11, 1), date(2026, 12, 1), dir_raw=tmp_path)

    assert mock_votos.call_count == 2
    assert mock_despesas.call_count == 2
