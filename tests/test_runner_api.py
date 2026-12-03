from unittest.mock import patch

from fastapi.testclient import TestClient

from radar import config, runner_api

client = TestClient(runner_api.app)


def test_run_sem_segredo_correto_retorna_401(monkeypatch):
    monkeypatch.setattr(config, "RUNNER_SECRET", "segredo-certo")
    resposta = client.post("/run", headers={"X-Runner-Secret": "errado"})
    assert resposta.status_code == 401


@patch("radar.runner_api.pipeline.executar_incremental")
@patch("radar.runner_api.load.criar_engine")
def test_run_com_segredo_correto_chama_pipeline_e_retorna_sucesso(
    mock_engine, mock_executar, monkeypatch
):
    monkeypatch.setattr(config, "RUNNER_SECRET", "segredo-certo")
    mock_executar.return_value = {"proposicoes": {"linhas_carregadas": 3}}

    resposta = client.post("/run", headers={"X-Runner-Secret": "segredo-certo"})

    assert resposta.status_code == 200
    assert resposta.json() == {"status": "sucesso", "resumo": {"proposicoes": {"linhas_carregadas": 3}}}


@patch("radar.runner_api.pipeline.executar_incremental")
@patch("radar.runner_api.load.criar_engine")
def test_run_quando_pipeline_falha_retorna_500_sem_vazar_detalhe(
    mock_engine, mock_executar, monkeypatch
):
    monkeypatch.setattr(config, "RUNNER_SECRET", "segredo-certo")
    mock_executar.side_effect = RuntimeError("postgresql://postgres:senha123@host/db")

    resposta = client.post("/run", headers={"X-Runner-Secret": "segredo-certo"})

    assert resposta.status_code == 500
    assert "senha123" not in resposta.text
    assert resposta.json()["status"] == "erro"


def test_get_run_retorna_405(monkeypatch):
    monkeypatch.setattr(config, "RUNNER_SECRET", "segredo-certo")
    resposta = client.get("/run")
    assert resposta.status_code == 405
