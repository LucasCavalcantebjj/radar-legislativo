from unittest.mock import MagicMock, call, patch

import pytest
import requests

from radar import api_client


def fake_response(status_code: int, json_data=None) -> MagicMock:
    resposta = MagicMock(spec=requests.Response)
    resposta.status_code = status_code
    resposta.ok = 200 <= status_code < 400
    resposta.json.return_value = json_data

    def raise_for_status():
        if not resposta.ok:
            raise requests.exceptions.HTTPError(f"{status_code} erro", response=resposta)

    resposta.raise_for_status.side_effect = raise_for_status
    return resposta


@patch("radar.api_client.time.sleep")
def test_retorna_resposta_quando_primeira_tentativa_tem_sucesso(mock_sleep):
    sessao = MagicMock()
    sessao.get.return_value = fake_response(200, {"dados": []})

    resposta = api_client.request_with_retry(sessao, "https://exemplo/teste")

    assert resposta.status_code == 200
    assert sessao.get.call_count == 1
    mock_sleep.assert_not_called()


@patch("radar.api_client.time.sleep")
def test_tenta_de_novo_em_erro_5xx_e_depois_tem_sucesso(mock_sleep):
    sessao = MagicMock()
    sessao.get.side_effect = [fake_response(503), fake_response(200, {"dados": []})]

    resposta = api_client.request_with_retry(sessao, "https://exemplo/teste")

    assert resposta.status_code == 200
    assert sessao.get.call_count == 2
    mock_sleep.assert_called_once_with(1)


@patch("radar.api_client.time.sleep")
def test_tenta_de_novo_em_status_429(mock_sleep):
    sessao = MagicMock()
    sessao.get.side_effect = [fake_response(429), fake_response(200, {"dados": []})]

    resposta = api_client.request_with_retry(sessao, "https://exemplo/teste")

    assert resposta.status_code == 200
    assert sessao.get.call_count == 2


@patch("radar.api_client.time.sleep")
def test_tenta_de_novo_em_timeout_e_connection_error(mock_sleep):
    sessao = MagicMock()
    sessao.get.side_effect = [
        requests.exceptions.Timeout(),
        requests.exceptions.ConnectionError(),
        fake_response(200, {"dados": []}),
    ]

    resposta = api_client.request_with_retry(sessao, "https://exemplo/teste")

    assert resposta.status_code == 200
    assert sessao.get.call_count == 3
    mock_sleep.assert_has_calls([call(1), call(2)])


@patch("radar.api_client.time.sleep")
def test_desiste_apos_max_tentativas_em_5xx(mock_sleep):
    sessao = MagicMock()
    sessao.get.return_value = fake_response(500)

    with pytest.raises(requests.exceptions.HTTPError):
        api_client.request_with_retry(sessao, "https://exemplo/teste")

    assert sessao.get.call_count == api_client.MAX_TENTATIVAS


@patch("radar.api_client.time.sleep")
def test_falha_na_hora_em_404_sem_tentar_de_novo(mock_sleep):
    sessao = MagicMock()
    sessao.get.return_value = fake_response(404)

    with pytest.raises(requests.exceptions.HTTPError):
        api_client.request_with_retry(sessao, "https://exemplo/teste")

    assert sessao.get.call_count == 1
    mock_sleep.assert_not_called()


def test_criar_sessao_define_header_accept_json():
    sessao = api_client.criar_sessao()

    assert sessao.headers["Accept"] == "application/json"


@patch("radar.api_client.time.sleep")
def test_get_all_retorna_dados_de_uma_pagina_unica(mock_sleep):
    sessao = MagicMock()
    sessao.get.return_value = fake_response(200, {"dados": [{"id": 1}, {"id": 2}], "links": []})

    dados = api_client.get_all(sessao, "partidos", {"itens": 100})

    assert dados == [{"id": 1}, {"id": 2}]
    assert sessao.get.call_count == 1


@patch("radar.api_client.time.sleep")
def test_get_all_segue_o_link_next_ate_acabar(mock_sleep):
    sessao = MagicMock()
    pagina_1 = fake_response(
        200,
        {
            "dados": [{"id": 1}],
            "links": [{"rel": "next", "href": "https://exemplo/proximo"}],
        },
    )
    pagina_2 = fake_response(200, {"dados": [{"id": 2}], "links": []})
    sessao.get.side_effect = [pagina_1, pagina_2]

    dados = api_client.get_all(sessao, "deputados")

    assert dados == [{"id": 1}, {"id": 2}]
    assert sessao.get.call_count == 2
    primeira_chamada, segunda_chamada = sessao.get.call_args_list
    assert segunda_chamada.args[0] == "https://exemplo/proximo"
    assert segunda_chamada.kwargs["params"] is None


@patch("radar.api_client.time.sleep")
def test_get_all_injeta_itens_100_na_primeira_chamada(mock_sleep):
    sessao = MagicMock()
    sessao.get.return_value = fake_response(200, {"dados": [], "links": []})

    api_client.get_all(sessao, "proposicoes", {"dataApresentacaoInicio": "2026-11-01"})

    _, kwargs = sessao.get.call_args
    assert kwargs["params"] == {"dataApresentacaoInicio": "2026-11-01", "itens": 100}


@patch("radar.api_client.time.sleep")
def test_get_all_nao_injeta_itens_quando_paginar_e_falso(mock_sleep):
    sessao = MagicMock()
    sessao.get.return_value = fake_response(200, {"dados": [{"nome": "Raimundo"}], "links": []})

    dados = api_client.get_all(sessao, "proposicoes/2656716/autores", paginar=False)

    assert dados == [{"nome": "Raimundo"}]
    _, kwargs = sessao.get.call_args
    assert kwargs["params"] is None


@patch("radar.api_client.time.sleep")
def test_get_one_retorna_o_objeto_dentro_de_dados(mock_sleep):
    sessao = MagicMock()
    sessao.get.return_value = fake_response(200, {"dados": {"id": 2656716, "siglaTipo": "PL"}})

    dados = api_client.get_one(sessao, "proposicoes/2656716")

    assert dados == {"id": 2656716, "siglaTipo": "PL"}
    sessao.get.assert_called_once_with(
        f"{api_client.BASE_URL}/proposicoes/2656716", params=None, timeout=api_client.TIMEOUT_SEGUNDOS
    )
