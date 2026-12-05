import json
from unittest.mock import MagicMock, patch

import pandas as pd

from radar import pipeline


def test_despesas_de_deputado_ausente_insere_placeholder_antes_de_carregar(tmp_path):
    """despesas.id_deputado tem FK pra deputados; um deputado que saiu da base (arquivo
    de despesas antigo ainda em disco) quebraria o upsert sem um placeholder, igual
    ja acontece para proposicao_autores e votos (achado da revisao do Bloco 2)."""
    pasta = tmp_path / "despesas" / "2026-11"
    pasta.mkdir(parents=True)
    (pasta / "999.json").write_text(json.dumps([{
        "ano": 2026, "mes": 11, "tipoDespesa": "HOSPEDAGEM", "codDocumento": "1",
        "dataDocumento": "2026-11-01", "numDocumento": "1", "valorDocumento": 10.0,
        "valorLiquido": 10.0, "valorGlosa": 0.0, "nomeFornecedor": "F",
        "cnpjCpfFornecedor": "123", "urlDocumento": None, "parcela": 0,
    }]), encoding="utf-8")

    deputados_df = pd.DataFrame({"id_deputado": [1, 2]})

    with patch("radar.pipeline.load.carregar_despesas") as mock_despesas, \
         patch("radar.pipeline.load.carregar_deputados") as mock_deputados:
        pipeline._transformar_e_carregar_despesas(MagicMock(), tmp_path, deputados_df)

    mock_deputados.assert_called_once()
    df_placeholder = mock_deputados.call_args[0][1]
    assert df_placeholder["id_deputado"].tolist() == [999]
    mock_despesas.assert_called_once()


def test_despesas_sem_deputado_ausente_nao_chama_carregar_deputados(tmp_path):
    pasta = tmp_path / "despesas" / "2026-11"
    pasta.mkdir(parents=True)
    (pasta / "1.json").write_text(json.dumps([{
        "ano": 2026, "mes": 11, "tipoDespesa": "HOSPEDAGEM", "codDocumento": "1",
        "dataDocumento": "2026-11-01", "numDocumento": "1", "valorDocumento": 10.0,
        "valorLiquido": 10.0, "valorGlosa": 0.0, "nomeFornecedor": "F",
        "cnpjCpfFornecedor": "123", "urlDocumento": None, "parcela": 0,
    }]), encoding="utf-8")

    deputados_df = pd.DataFrame({"id_deputado": [1, 2]})

    with patch("radar.pipeline.load.carregar_despesas"), \
         patch("radar.pipeline.load.carregar_deputados") as mock_deputados:
        pipeline._transformar_e_carregar_despesas(MagicMock(), tmp_path, deputados_df)

    mock_deputados.assert_not_called()
