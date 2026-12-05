import json
from unittest.mock import MagicMock, patch

import pandas as pd

from radar import pipeline


def test_deputado_orfao_de_votos_sem_partidos_df_nao_sobrescreve_partidos(tmp_path):
    """Mesmo achado do deputados_df=None, mas no caminho de votos: um deputado orfao
    aciona completar_partidos_ausentes, que nao pode tratar todo mundo como extinto
    quando partidos_df e None (achado da revisao do Bloco 2)."""
    pasta_vot = tmp_path / "votacoes" / "2026-12-03" / "exec1"
    pasta_vot.mkdir(parents=True)
    (pasta_vot / "pagina_0001.json").write_text(json.dumps([{
        "id": "v1", "data": "2026-12-01", "dataHoraRegistro": "2026-12-01T10:00:00",
        "siglaOrgao": "PLEN", "uriProposicaoObjeto": None, "descricao": "d", "aprovacao": 1,
    }]), encoding="utf-8")
    (tmp_path / "votos").mkdir()
    (tmp_path / "votos" / "v1.json").write_text(json.dumps([{
        "tipoVoto": "Sim", "dataRegistroVoto": "2026-12-01T10:00:00",
        "deputado_": {
            "id": 999, "uri": "https://dadosabertos.camara.leg.br/api/v2/deputados/999",
            "nome": "Fulano", "siglaPartido": "PL",
            "uriPartido": "https://dadosabertos.camara.leg.br/api/v2/partidos/37906",
            "siglaUf": "SP", "idLegislatura": 57, "urlFoto": None, "email": None,
        },
    }]), encoding="utf-8")

    deputados_df = pd.DataFrame({"id_deputado": [1]})

    with patch("radar.pipeline.load.carregar_votacoes"), \
         patch("radar.pipeline.load.carregar_votos"), \
         patch("radar.pipeline.load.carregar_deputados"), \
         patch("radar.pipeline.load.carregar_partidos") as mock_partidos:
        pipeline._transformar_e_carregar_votacoes_e_votos(
            MagicMock(), tmp_path, deputados_df=deputados_df, partidos_df=None
        )

    mock_partidos.assert_not_called()
