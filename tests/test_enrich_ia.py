import json
from types import SimpleNamespace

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
