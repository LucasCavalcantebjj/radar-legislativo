import pandas as pd

from radar import validate


def test_deduplicar_por_pk_mantem_a_ultima_ocorrencia():
    df = pd.DataFrame({"id_deputado": [1, 1, 2], "nome": ["velho", "novo", "unico"]})

    resultado, descartados = validate.deduplicar_por_pk(df, pk="id_deputado")

    assert resultado["nome"].tolist() == ["novo", "unico"]
    assert descartados == 1


def test_deduplicar_por_pk_descarta_pk_nula():
    df = pd.DataFrame({"id_deputado": [1, None], "nome": ["a", "b"]})

    resultado, descartados = validate.deduplicar_por_pk(df, pk="id_deputado")

    assert resultado["nome"].tolist() == ["a"]
    assert descartados == 1


def test_deduplicar_por_pk_aceita_chave_composta():
    """votos e proposicao_autores tem PK composta; sem isso, duas linhas com a mesma
    (id_votacao, id_deputado) no mesmo lote quebram o ON CONFLICT do upsert (achado
    da revisao do Bloco 2)."""
    df = pd.DataFrame({
        "id_votacao": ["v1", "v1", "v2"],
        "id_deputado": [1, 1, 1],
        "tipo_voto": ["Sim", "Nao", "Sim"],
    })

    resultado, descartados = validate.deduplicar_por_pk(df, pk=["id_votacao", "id_deputado"])

    assert resultado["tipo_voto"].tolist() == ["Nao", "Sim"]
    assert descartados == 1


def test_validar_proposicoes_descarta_ementa_nula():
    df = pd.DataFrame({
        "id_proposicao": [1, 2],
        "sigla_tipo": ["PL", "PL"],
        "ementa": ["tem ementa", None],
        "data_apresentacao": pd.to_datetime(["2026-11-20", "2026-11-20"]),
    })

    resultado, resumo = validate.validar_proposicoes(df)

    assert resultado["id_proposicao"].tolist() == [1]
    assert resumo["descartadas_campo_obrigatorio"] == 1


def test_validar_proposicoes_descarta_data_fora_da_legislatura():
    df = pd.DataFrame({
        "id_proposicao": [1, 2],
        "sigla_tipo": ["PL", "PL"],
        "ementa": ["a", "b"],
        "data_apresentacao": pd.to_datetime(["2026-11-20", "2020-01-01"]),
    })

    resultado, resumo = validate.validar_proposicoes(df)

    assert resultado["id_proposicao"].tolist() == [1]
    assert resumo["descartadas_fora_do_periodo"] == 1


def test_validar_despesas_descarta_valor_documento_nao_positivo_mas_mantem_liquido_negativo():
    df = pd.DataFrame({
        "id_despesa": ["a", "b", "c"],
        "id_deputado": [1, 1, 1],
        "valor_documento": [100.0, 0.0, 50.0],
        "valor_liquido": [100.0, 0.0, -50.0],
        "flag_valor_negativo": [False, False, True],
    })

    resultado, resumo = validate.validar_despesas(df)

    assert sorted(resultado["id_despesa"].tolist()) == ["a", "c"]
    assert resumo["descartadas_valor_documento_nao_positivo"] == 1


def test_validar_votos_adiciona_deputados_orfaos_na_dimensao():
    votos = pd.DataFrame({"id_votacao": ["v1"], "id_deputado": [999], "tipo_voto": ["Sim"]})
    deputados_existentes = pd.DataFrame({"id_deputado": [1, 2]})

    orfaos = validate.encontrar_deputados_orfaos(votos, deputados_existentes)

    assert orfaos == [999]


def test_validar_votos_sem_orfaos_retorna_lista_vazia():
    votos = pd.DataFrame({"id_votacao": ["v1"], "id_deputado": [1], "tipo_voto": ["Sim"]})
    deputados_existentes = pd.DataFrame({"id_deputado": [1, 2]})

    orfaos = validate.encontrar_deputados_orfaos(votos, deputados_existentes)

    assert orfaos == []


def test_completar_partidos_ausentes_cria_placeholder_para_partido_extinto():
    deputados = pd.DataFrame({
        "id_deputado": [1, 2],
        "id_partido": [37906, 36852],
        "sigla_partido": ["PL", "PARTIDO_EXTINTO"],
    })

    faltantes = validate.completar_partidos_ausentes(deputados, partidos_existentes_ids={37906})

    assert faltantes["id_partido"].tolist() == [36852]
    assert faltantes.iloc[0]["sigla"] == "PARTIDO_EXTINTO"
    assert faltantes.iloc[0]["nome"] == "PARTIDO_EXTINTO"


def test_completar_partidos_ausentes_sem_faltantes_retorna_vazio():
    deputados = pd.DataFrame({"id_deputado": [1], "id_partido": [37906], "sigla_partido": ["PL"]})

    faltantes = validate.completar_partidos_ausentes(deputados, partidos_existentes_ids={37906})

    assert faltantes.empty


def test_deputados_faltantes_de_autores_cria_linha_minima():
    dados_autores = [
        {"uri": "https://dadosabertos.camara.leg.br/api/v2/deputados/78", "nome": "Fulano Antigo"},
        {"uri": "https://dadosabertos.camara.leg.br/api/v2/deputados/1", "nome": "Ja Existe"},
    ]

    faltantes = validate.deputados_faltantes_de_autores(dados_autores, ids_existentes={1})

    assert faltantes["id_deputado"].tolist() == [78]
    assert faltantes.iloc[0]["nome"] == "Fulano Antigo"
    assert pd.isna(faltantes.iloc[0]["id_partido"])


def test_deputados_faltantes_de_autores_sem_faltantes_retorna_vazio():
    dados_autores = [{"uri": "https://dadosabertos.camara.leg.br/api/v2/deputados/1", "nome": "X"}]

    faltantes = validate.deputados_faltantes_de_autores(dados_autores, ids_existentes={1})

    assert faltantes.empty


def test_deputados_de_votos_ausentes_monta_linha_completa_a_partir_do_deputado_():
    dados_votos = [{
        "tipoVoto": "Sim", "dataRegistroVoto": "2026-11-25T17:35:27",
        "deputado_": {
            "id": 999, "uri": "https://dadosabertos.camara.leg.br/api/v2/deputados/999",
            "nome": "Fulano", "siglaPartido": "PL",
            "uriPartido": "https://dadosabertos.camara.leg.br/api/v2/partidos/37906",
            "siglaUf": "MT", "idLegislatura": 57, "urlFoto": "https://foto", "email": None,
        },
    }]

    faltantes = validate.deputados_de_votos_ausentes(dados_votos, ids_existentes=set())

    assert faltantes.iloc[0]["id_deputado"] == 999
    assert faltantes.iloc[0]["id_partido"] == 37906
    assert faltantes.iloc[0]["sigla_uf"] == "MT"


def test_deputados_de_votos_ausentes_sem_faltantes_retorna_vazio():
    dados_votos = [{"tipoVoto": "Sim", "dataRegistroVoto": "x",
                    "deputado_": {"id": 1, "uri": "https://dadosabertos.camara.leg.br/api/v2/deputados/1"}}]

    faltantes = validate.deputados_de_votos_ausentes(dados_votos, ids_existentes={1})

    assert faltantes.empty
