import json
from unittest.mock import MagicMock, patch

from radar import pipeline


def _escrever(caminho, dados):
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados), encoding="utf-8")


def _listagem(tmp_path, ids):
    _escrever(
        tmp_path / "proposicoes" / "2026-12-03" / "exec1" / "pagina_0001.json",
        [{"id": i, "siglaTipo": "PL"} for i in ids],
    )


def _detalhe(tmp_path, id_prop):
    _escrever(tmp_path / "proposicoes_detalhe" / f"{id_prop}.json", {
        "id": id_prop, "siglaTipo": "PL", "numero": 1, "ano": 2026, "ementa": "e",
        "dataApresentacao": "2026-12-01", "urlInteiroTeor": None,
        "statusProposicao": {"descricaoSituacao": "s", "siglaOrgao": "MESA"},
    })


def _autores(tmp_path, id_prop, id_deputado):
    _escrever(tmp_path / "proposicoes_autores" / f"{id_prop}.json", [{
        "uri": f"https://dadosabertos.camara.leg.br/api/v2/deputados/{id_deputado}",
        "nome": "X", "codTipo": 10000, "ordemAssinatura": 1, "proponente": 1,
    }])


@patch("radar.pipeline.load.carregar_deputados")
@patch("radar.pipeline.load.carregar_proposicao_autores")
@patch("radar.pipeline.load.carregar_proposicoes")
def test_autores_de_proposicao_sem_detalhe_nao_sao_carregados(
    mock_carregar_prop, mock_carregar_autores, mock_carregar_deputados, tmp_path
):
    """Se /proposicoes/{id} deu 404 na extracao, a proposicao nunca entra em `proposicoes`
    (FK de proposicao_autores.id_proposicao) — carregar os autores mesmo assim quebraria
    o upsert inteiro da tabela (achado da revisao do Bloco 2)."""
    _listagem(tmp_path, [111, 222])
    _detalhe(tmp_path, 111)
    _autores(tmp_path, 111, 1)
    _autores(tmp_path, 222, 1)

    pipeline._transformar_e_carregar_proposicoes(MagicMock(), tmp_path, deputados_df=None)

    df_autores = mock_carregar_autores.call_args[0][1]
    assert df_autores["id_proposicao"].tolist() == [111]
