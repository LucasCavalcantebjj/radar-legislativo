import importlib
import logging
from unittest.mock import patch

from fastapi.testclient import TestClient

from radar import config, runner_api

client = TestClient(runner_api.app)


@patch("logging.basicConfig")
def test_modulo_configura_logging_basico_ao_importar(mock_basic_config):
    """Sem isso, uvicorn nao configura o root logger e os logger.info/warning do
    pipeline (extract, load, transform) somem no runner deployado (achado da revisao final)."""
    importlib.reload(runner_api)
    mock_basic_config.assert_called_once_with(
        level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s"
    )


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
    mock_engine.return_value.dispose.assert_called_once()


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
    mock_engine.return_value.dispose.assert_called_once()


def test_get_run_retorna_405(monkeypatch):
    monkeypatch.setattr(config, "RUNNER_SECRET", "segredo-certo")
    resposta = client.get("/run")
    assert resposta.status_code == 405


def test_run_enquanto_outra_execucao_esta_em_andamento_retorna_409(monkeypatch):
    """Duas chamadas simultaneas (retry do n8n, clique duplo) nao podem rodar o pipeline
    em paralelo e martelar a API da Camara duas vezes (achado da revisao final)."""
    monkeypatch.setattr(config, "RUNNER_SECRET", "segredo-certo")
    runner_api._lock_execucao.acquire()
    try:
        resposta = client.post("/run", headers={"X-Runner-Secret": "segredo-certo"})
        assert resposta.status_code == 409
        assert resposta.json() == {"status": "ocupado"}
    finally:
        runner_api._lock_execucao.release()
