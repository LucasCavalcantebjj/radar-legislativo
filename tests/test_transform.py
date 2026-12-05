from radar import transform


def test_transformar_partidos_renomeia_colunas():
    dados = [{"id": 36898, "sigla": "AVANTE", "nome": "Avante", "uri": "x"}]

    df = transform.transformar_partidos(dados)

    assert list(df.columns) == ["id_partido", "sigla", "nome"]
    assert df.iloc[0].to_dict() == {"id_partido": 36898, "sigla": "AVANTE", "nome": "Avante"}


def test_transformar_deputados_extrai_id_partido_da_uri():
    dados = [
        {
            "id": 220593,
            "nome": "Abilio Brunini",
            "siglaPartido": "PL",
            "uriPartido": "https://dadosabertos.camara.leg.br/api/v2/partidos/37906",
            "siglaUf": "MT",
            "idLegislatura": 57,
            "urlFoto": "https://foto",
            "email": None,
        }
    ]

    df = transform.transformar_deputados(dados)

    linha = df.iloc[0]
    assert linha["id_deputado"] == 220593
    assert linha["id_partido"] == 37906
    assert linha["sigla_partido"] == "PL"
    assert linha["sigla_uf"] == "MT"


def test_transformar_deputados_com_uripartido_nula_vira_id_partido_nulo():
    dados = [{"id": 1, "nome": "X", "siglaPartido": None, "uriPartido": None, "siglaUf": "SP",
              "idLegislatura": 57, "urlFoto": None, "email": None}]

    df = transform.transformar_deputados(dados)

    assert df.iloc[0]["id_partido"] is None or str(df.iloc[0]["id_partido"]) == "nan"


def test_transformar_proposicoes_flatten_status_e_junta_temas():
    detalhes = [
        {
            "id": 2656716,
            "siglaTipo": "PL",
            "numero": 5918,
            "ano": 2026,
            "ementa": "Dispõe sobre X.",
            "dataApresentacao": "2026-11-23T01:38",
            "urlInteiroTeor": "https://teor",
            "statusProposicao": {
                "descricaoSituacao": "Aguardando Autorização do Despacho",
                "siglaOrgao": "MESA",
            },
        }
    ]
    temas_por_id = {2656716: ["Meio Ambiente e Desenvolvimento Sustentável", "Economia"]}

    df = transform.transformar_proposicoes(detalhes, temas_por_id)

    linha = df.iloc[0]
    assert linha["id_proposicao"] == 2656716
    assert linha["sigla_tipo"] == "PL"
    assert linha["situacao"] == "Aguardando Autorização do Despacho"
    assert linha["orgao_situacao"] == "MESA"
    assert linha["url_inteiro_teor"] == "https://teor"
    assert linha["temas_camara"] == ["Meio Ambiente e Desenvolvimento Sustentável", "Economia"]
    assert str(linha["data_apresentacao"]) == "2026-11-23 01:38:00"


def test_transformar_proposicoes_sem_temas_vira_lista_vazia():
    detalhes = [{
        "id": 1, "siglaTipo": "PL", "numero": 1, "ano": 2026, "ementa": "e",
        "dataApresentacao": "2026-11-23T01:38", "urlInteiroTeor": None,
        "statusProposicao": {"descricaoSituacao": "s", "siglaOrgao": "MESA"},
    }]

    df = transform.transformar_proposicoes(detalhes, {})

    assert df.iloc[0]["temas_camara"] == []


def test_transformar_proposicao_autores_extrai_id_deputado_da_uri():
    dados = [{"uri": "https://dadosabertos.camara.leg.br/api/v2/deputados/74084",
              "codTipo": 10000, "ordemAssinatura": 1, "proponente": 1}]

    df = transform.transformar_proposicao_autores(dados, id_proposicao=2656716)

    linha = df.iloc[0]
    assert linha["id_proposicao"] == 2656716
    assert linha["id_deputado"] == 74084
    assert linha["ordem_assinatura"] == 1
    assert bool(linha["proponente"]) is True


def test_transformar_proposicao_autores_sem_proponente_vira_falso():
    """proponente ausente virava NaN -> True com astype(bool) direto (bool(nan) e
    verdadeiro em Python/pandas); um coautor sem o campo nao pode virar proponente
    (achado da revisao do Bloco 2)."""
    dados = [{"uri": "https://dadosabertos.camara.leg.br/api/v2/deputados/1",
              "codTipo": 10000, "ordemAssinatura": 2}]

    df = transform.transformar_proposicao_autores(dados, id_proposicao=1)

    assert bool(df.iloc[0]["proponente"]) is False


def test_transformar_proposicao_autores_ignora_autores_que_nao_sao_deputados():
    """/autores tambem traz comissoes, Senado, Poder Executivo etc (codTipo != 10000),
    que nao existem em /deputados e nao devem virar linha em proposicao_autores."""
    dados = [
        {"uri": "https://dadosabertos.camara.leg.br/api/v2/deputados/74084", "nome": "Raimundo Santos",
         "codTipo": 10000, "tipo": "Deputado(a)", "ordemAssinatura": 1, "proponente": 1},
        {"uri": "https://dadosabertos.camara.leg.br/api/v2/orgaos/539385", "nome": "Comissão de Comunicação",
         "codTipo": 2, "tipo": "COMISSÃO PERMANENTE", "ordemAssinatura": 2, "proponente": 0},
    ]

    df = transform.transformar_proposicao_autores(dados, id_proposicao=2656716)

    assert df["id_deputado"].tolist() == [74084]


def test_transformar_votacoes_converte_aprovacao_para_booleano_e_extrai_proposicao_objeto():
    dados = [{
        "id": "2532113-40", "data": "2026-11-26", "dataHoraRegistro": "2026-11-26T11:53:03",
        "siglaOrgao": "PLEN", "uriProposicaoObjeto": "https://dadosabertos.camara.leg.br/api/v2/proposicoes/999",
        "descricao": "Aprovada a Redação Final", "aprovacao": 1,
    }]

    df = transform.transformar_votacoes(dados)

    linha = df.iloc[0]
    assert linha["id_votacao"] == "2532113-40"
    assert linha["id_proposicao_objeto"] == 999
    assert bool(linha["aprovacao"]) is True


def test_transformar_votacoes_com_uri_vazia_vira_nulo():
    """_id_da_uri so tratava None/NaN; uriProposicaoObjeto == "" (string vazia, nao nulo)
    quebrava com ValueError em int("") em vez de virar nulo (achado da revisao do Bloco 2)."""
    dados = [{"id": "x", "data": "2026-11-26", "dataHoraRegistro": "2026-11-26T11:53:03",
              "siglaOrgao": "PLEN", "uriProposicaoObjeto": "", "descricao": "d", "aprovacao": None}]

    df = transform.transformar_votacoes(dados)

    assert df.iloc[0]["id_proposicao_objeto"] is None or str(df.iloc[0]["id_proposicao_objeto"]) == "nan"


def test_transformar_votacoes_sem_proposicao_objeto_vira_nulo():
    dados = [{"id": "x", "data": "2026-11-26", "dataHoraRegistro": "2026-11-26T11:53:03",
              "siglaOrgao": "PLEN", "uriProposicaoObjeto": None, "descricao": "d", "aprovacao": None}]

    df = transform.transformar_votacoes(dados)

    assert df.iloc[0]["id_proposicao_objeto"] is None or str(df.iloc[0]["id_proposicao_objeto"]) == "nan"


def test_transformar_votacoes_com_uri_e_nulo_misturados_na_mesma_carga():
    """Lista real: pandas guarda uriProposicaoObjeto nulo como float NaN quando a coluna e mista."""
    dados = [
        {"id": "a", "data": "2026-11-26", "dataHoraRegistro": "2026-11-26T11:53:03", "siglaOrgao": "PLEN",
         "uriProposicaoObjeto": "https://dadosabertos.camara.leg.br/api/v2/proposicoes/999",
         "descricao": "d", "aprovacao": 1},
        {"id": "b", "data": "2026-11-26", "dataHoraRegistro": "2026-11-26T11:53:03", "siglaOrgao": "PLEN",
         "uriProposicaoObjeto": None, "descricao": "d", "aprovacao": None},
    ]

    df = transform.transformar_votacoes(dados)

    assert df.iloc[0]["id_proposicao_objeto"] == 999
    assert df.iloc[1]["id_proposicao_objeto"] is None or str(df.iloc[1]["id_proposicao_objeto"]) == "nan"


def test_transformar_votos_extrai_id_deputado_de_deputado_sublinhado():
    dados = [{"tipoVoto": "Sim", "dataRegistroVoto": "2026-11-25T17:35:27",
              "deputado_": {"id": 220618, "uri": "https://dadosabertos.camara.leg.br/api/v2/deputados/220618"}}]

    df = transform.transformar_votos(dados, id_votacao="2532113-40")

    linha = df.iloc[0]
    assert linha["id_votacao"] == "2532113-40"
    assert linha["id_deputado"] == 220618
    assert linha["tipo_voto"] == "Sim"


def test_transformar_despesas_gera_id_despesa_estavel_e_mantem_valor_negativo():
    dados = [{"ano": 2026, "mes": 10, "tipoDespesa": "HOSPEDAGEM", "codDocumento": "8161842",
              "dataDocumento": "2026-10-05T00:00:00", "numDocumento": "12722",
              "valorDocumento": 1542.25, "valorLiquido": -1542.25, "valorGlosa": 0.0,
              "nomeFornecedor": "M C G MONTEIRO LTDA", "cnpjCpfFornecedor": "078.102.820/00212",
              "urlDocumento": "https://doc", "parcela": 0}]

    df = transform.transformar_despesas(dados, id_deputado=204379)

    linha = df.iloc[0]
    assert linha["id_deputado"] == 204379
    assert linha["valor_liquido"] == -1542.25
    assert linha["cnpj_cpf_fornecedor"] == "07810282000212"
    assert isinstance(linha["id_despesa"], str) and len(linha["id_despesa"]) == 32

    df2 = transform.transformar_despesas(dados, id_deputado=204379)
    assert df2.iloc[0]["id_despesa"] == linha["id_despesa"]
