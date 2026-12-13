import json
from types import SimpleNamespace
from unittest.mock import patch

from sqlalchemy.exc import IntegrityError

from radar import enrich_ia

PROPOSICAO = {
    "id_proposicao": 2649670,
    "sigla_tipo": "PL",
    "numero": 5725,
    "ano": 2026,
    "ementa": "Altera a Lei das Eleicoes para disciplinar a autenticacao biometrica.",
    "ementa_detalhada": None,
    "keywords": "biometria; eleicao",
}


def test_montar_mensagem_usuario_inclui_identificacao_e_ementa():
    mensagem = enrich_ia.montar_mensagem_usuario(PROPOSICAO)
    assert "PL 5725/2026" in mensagem
    assert PROPOSICAO["ementa"] in mensagem
    assert "biometria; eleicao" in mensagem


def test_montar_mensagem_usuario_sem_ementa_detalhada_usa_placeholder():
    mensagem = enrich_ia.montar_mensagem_usuario(PROPOSICAO)
    assert "(nao informado)" in mensagem


def test_calcular_custo_usd_multiplica_pelo_preco_do_modelo():
    custo = enrich_ia.calcular_custo_usd(input_tokens=1_000_000, output_tokens=1_000_000, modelo="claude-haiku-4-5")
    assert custo == 1.00 + 5.00


def test_calcular_custo_usd_eh_proporcional():
    custo = enrich_ia.calcular_custo_usd(input_tokens=500_000, output_tokens=0, modelo="claude-haiku-4-5")
    assert custo == 0.50


def test_ler_detalhe_bruto_le_campos_do_json(tmp_path):
    dir_detalhe = tmp_path / "proposicoes_detalhe"
    dir_detalhe.mkdir()
    (dir_detalhe / "2649670.json").write_text(
        json.dumps({"ementaDetalhada": "detalhe completo", "keywords": "a; b"}), encoding="utf-8"
    )
    detalhe = enrich_ia.ler_detalhe_bruto(2649670, tmp_path)
    assert detalhe == {"ementaDetalhada": "detalhe completo", "keywords": "a; b"}


def test_ler_detalhe_bruto_sem_arquivo_retorna_vazio(tmp_path):
    assert enrich_ia.ler_detalhe_bruto(999, tmp_path) == {}


def _resposta_fake(tema="Tecnologia, Dados e IA", relevancia="alta", resumo="Resumo.", input_tokens=120, output_tokens=60):
    bloco_tool = SimpleNamespace(type="tool_use", input={"tema": tema, "relevancia": relevancia, "resumo_executivo": resumo})
    return SimpleNamespace(content=[bloco_tool], usage=SimpleNamespace(input_tokens=input_tokens, output_tokens=output_tokens))


def test_classificar_proposicao_extrai_o_tool_use_e_o_uso_de_tokens():
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: _resposta_fake()))
    resultado = enrich_ia.classificar_proposicao(client, PROPOSICAO, modelo="claude-haiku-4-5")
    assert resultado["tema"] == "Tecnologia, Dados e IA"
    assert resultado["relevancia"] == "alta"
    assert resultado["resumo_executivo"] == "Resumo."
    assert resultado["input_tokens"] == 120
    assert resultado["output_tokens"] == 60


def test_classificar_proposicao_forca_o_tool_use_da_ferramenta_certa():
    chamadas = {}

    def fake_create(**kwargs):
        chamadas.update(kwargs)
        return _resposta_fake()

    client = SimpleNamespace(messages=SimpleNamespace(create=fake_create))
    enrich_ia.classificar_proposicao(client, PROPOSICAO, modelo="claude-haiku-4-5")
    assert chamadas["tool_choice"] == {"type": "tool", "name": "classificar_proposicao"}
    assert chamadas["model"] == "claude-haiku-4-5"


@patch("radar.enrich_ia.load.registrar_execucao_ia")
@patch("radar.enrich_ia.load.salvar_classificacao_ia")
@patch("radar.enrich_ia.load.selecionar_proposicoes_pendentes_ia")
def test_enriquecer_nao_aborta_o_lote_quando_salvar_falha_por_constraint(
    mock_pendentes, mock_salvar, mock_registrar
):
    # reproduz o caso real: a Anthropic devolveu "media" com acento ("média"), violando o
    # check constraint de relevancia_ia (sql/001_schema.sql) so na 2a proposicao do lote.
    mock_pendentes.return_value = [
        {**PROPOSICAO, "id_proposicao": 1},
        {**PROPOSICAO, "id_proposicao": 2},
        {**PROPOSICAO, "id_proposicao": 3},
    ]
    mock_salvar.side_effect = [None, IntegrityError("update proposicoes...", {}, Exception("check constraint")), None]
    respostas = iter([_resposta_fake(), _resposta_fake(), _resposta_fake()])
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: next(respostas)))

    resultado = enrich_ia.enriquecer(engine=None, client=client, limite=3)

    assert resultado["processadas"] == 2
    assert resultado["erros"] == 1
    mock_registrar.assert_called_once()
    assert mock_salvar.call_count == 3


def test_classificar_proposicao_rejeita_tema_sem_correspondencia_proxima():
    # achado real rodando o lote de ~900 proposicoes: a IA devolveu variacoes corrompidas
    # de "Tributario e Fiscal" em ~3% dos casos, mesmo com tool_choice forcado. tema_ia nao
    # tem check constraint no banco (so relevancia_ia tem), entao sem essa validacao essas
    # proposicoes ficavam marcadas como classificadas com um tema que nao existe.
    client = SimpleNamespace(
        messages=SimpleNamespace(create=lambda **kwargs: _resposta_fake(tema="Tema Que Nao Existe De Jeito Nenhum"))
    )
    try:
        enrich_ia.classificar_proposicao(client, PROPOSICAO, modelo="claude-haiku-4-5")
        assert False, "deveria ter levantado ValueError"
    except ValueError as erro:
        assert "Tema Que Nao Existe De Jeito Nenhum" in str(erro)


def test_classificar_proposicao_rejeita_relevancia_sem_correspondencia_proxima():
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: _resposta_fake(relevancia="xpto")))
    try:
        enrich_ia.classificar_proposicao(client, PROPOSICAO, modelo="claude-haiku-4-5")
        assert False, "deveria ter levantado ValueError"
    except ValueError as erro:
        assert "xpto" in str(erro)


def test_classificar_proposicao_normaliza_variacao_proxima_do_tema():
    # as variacoes reais observadas rodando o lote inteiro: "Tributo e Fiscal", "Tributos e
    # Fiscal", "Tributo Fiscal" etc. — todas com similaridade >= 0.7 contra o tema real, bem
    # acima da maior similaridade entre dois temas DIFERENTES de verdade (0.61, conferido em
    # radar.temas.TEMAS). Corrigir em vez de descartar evita rejeitar/reprocessar pra sempre
    # algo que a IA so errou a ortografia exata.
    client = SimpleNamespace(
        messages=SimpleNamespace(create=lambda **kwargs: _resposta_fake(tema="Tributo e Fiscal"))
    )
    resultado = enrich_ia.classificar_proposicao(client, PROPOSICAO, modelo="claude-haiku-4-5")
    assert resultado["tema"] == "Tributário e Fiscal"


def test_classificar_proposicao_normaliza_variacao_proxima_da_relevancia():
    client = SimpleNamespace(
        messages=SimpleNamespace(create=lambda **kwargs: _resposta_fake(relevancia="média"))
    )
    resultado = enrich_ia.classificar_proposicao(client, PROPOSICAO, modelo="claude-haiku-4-5")
    assert resultado["relevancia"] == "media"


@patch("radar.enrich_ia.load.registrar_execucao_ia")
@patch("radar.enrich_ia.load.salvar_classificacao_ia")
@patch("radar.enrich_ia.load.selecionar_proposicoes_pendentes_ia")
def test_enriquecer_conta_como_erro_quando_a_ia_devolve_tema_invalido(
    mock_pendentes, mock_salvar, mock_registrar
):
    mock_pendentes.return_value = [{**PROPOSICAO, "id_proposicao": 1}, {**PROPOSICAO, "id_proposicao": 2}]
    respostas = iter([_resposta_fake(tema="Tema Que Nao Existe De Jeito Nenhum"), _resposta_fake()])
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kwargs: next(respostas)))

    resultado = enrich_ia.enriquecer(engine=None, client=client, limite=2)

    assert resultado["processadas"] == 1
    assert resultado["erros"] == 1
    mock_salvar.assert_called_once()
