import json
from unittest.mock import MagicMock, patch

from radar import pipeline


def test_sem_partidos_df_nao_sobrescreve_partidos_existentes(tmp_path):
    """Quando partidos_df vem None (ex: --reprocessar sem o raw de partidos), nao da pra
    saber quais partidos existem de verdade no banco — tratar todos como 'extintos' e
    sobrescrever nome/sigla seria pior que nao fazer nada (achado da revisao do Bloco 2)."""
    pasta = tmp_path / "deputados" / "2026-12-03" / "exec1"
    pasta.mkdir(parents=True)
    (pasta / "pagina_0001.json").write_text(json.dumps([{
        "id": 1, "nome": "X", "siglaPartido": "PL",
        "uriPartido": "https://dadosabertos.camara.leg.br/api/v2/partidos/37906",
        "siglaUf": "SP", "idLegislatura": 57, "urlFoto": None, "email": None,
    }]), encoding="utf-8")

    with patch("radar.pipeline.load.carregar_deputados"), \
         patch("radar.pipeline.load.carregar_partidos") as mock_partidos:
        pipeline._transformar_e_carregar_deputados(MagicMock(), tmp_path, partidos_df=None)

    mock_partidos.assert_not_called()
