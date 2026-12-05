import hashlib
import re
from typing import Any

import pandas as pd


def _id_da_uri(uri: str | None) -> int | None:
    """uri pode vir como float NaN (não str None) quando a coluna é mista, caso real em votacoes."""
    if pd.isna(uri) or uri == "":
        return None
    return int(uri.rstrip("/").split("/")[-1])


def transformar_partidos(dados: list[dict[str, Any]]) -> pd.DataFrame:
    df = pd.DataFrame(dados)
    return df.rename(columns={"id": "id_partido"})[["id_partido", "sigla", "nome"]]


def transformar_deputados(dados: list[dict[str, Any]]) -> pd.DataFrame:
    df = pd.DataFrame(dados)
    df["id_partido"] = df["uriPartido"].apply(_id_da_uri)
    df = df.rename(
        columns={
            "id": "id_deputado",
            "siglaPartido": "sigla_partido",
            "siglaUf": "sigla_uf",
            "idLegislatura": "id_legislatura",
            "urlFoto": "url_foto",
        }
    )
    return df[
        ["id_deputado", "nome", "id_partido", "sigla_partido", "sigla_uf", "id_legislatura", "url_foto", "email"]
    ]


def transformar_proposicoes(
    detalhes: list[dict[str, Any]], temas_por_id: dict[int, list[str]]
) -> pd.DataFrame:
    df = pd.json_normalize(detalhes)
    df["temas_camara"] = df["id"].apply(lambda id_prop: temas_por_id.get(id_prop, []))
    df["data_apresentacao"] = pd.to_datetime(df["dataApresentacao"], errors="coerce")
    df = df.rename(
        columns={
            "id": "id_proposicao",
            "siglaTipo": "sigla_tipo",
            "urlInteiroTeor": "url_inteiro_teor",
            "statusProposicao.descricaoSituacao": "situacao",
            "statusProposicao.siglaOrgao": "orgao_situacao",
        }
    )
    return df[
        [
            "id_proposicao",
            "sigla_tipo",
            "numero",
            "ano",
            "ementa",
            "data_apresentacao",
            "situacao",
            "orgao_situacao",
            "url_inteiro_teor",
            "temas_camara",
        ]
    ]


COD_TIPO_DEPUTADO = 10000


def filtrar_autores_deputados(dados: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """/autores tambem traz comissoes, Senado, Poder Executivo etc (codTipo != 10000);
    so deputados de fato tem linha em deputados, o resto quebraria a FK (confirmado 01/12/2026)."""
    return [autor for autor in dados if autor.get("codTipo") == COD_TIPO_DEPUTADO]


def transformar_proposicao_autores(dados: list[dict[str, Any]], id_proposicao: int) -> pd.DataFrame:
    df = pd.DataFrame(filtrar_autores_deputados(dados))
    if df.empty:
        return pd.DataFrame(columns=["id_proposicao", "id_deputado", "ordem_assinatura", "proponente"])
    df["id_proposicao"] = id_proposicao
    df["id_deputado"] = df["uri"].apply(_id_da_uri)
    if "proponente" not in df.columns:
        df["proponente"] = False
    df["proponente"] = df["proponente"].fillna(False).astype(bool)
    return df.rename(columns={"ordemAssinatura": "ordem_assinatura"})[
        ["id_proposicao", "id_deputado", "ordem_assinatura", "proponente"]
    ]


def transformar_votacoes(dados: list[dict[str, Any]]) -> pd.DataFrame:
    df = pd.DataFrame(dados)
    df["id_proposicao_objeto"] = df["uriProposicaoObjeto"].apply(_id_da_uri)
    df["aprovacao"] = df["aprovacao"].astype("boolean")
    df["data"] = pd.to_datetime(df["data"], errors="coerce").dt.date
    df["dataHoraRegistro"] = pd.to_datetime(df["dataHoraRegistro"], errors="coerce")
    return df.rename(
        columns={
            "id": "id_votacao",
            "siglaOrgao": "sigla_orgao",
            "dataHoraRegistro": "data_hora_registro",
        }
    )[
        [
            "id_votacao",
            "data",
            "data_hora_registro",
            "sigla_orgao",
            "id_proposicao_objeto",
            "descricao",
            "aprovacao",
        ]
    ]


def transformar_votos(dados: list[dict[str, Any]], id_votacao: str) -> pd.DataFrame:
    df = pd.DataFrame(dados)
    if df.empty:
        return pd.DataFrame(columns=["id_votacao", "id_deputado", "tipo_voto", "data_registro"])
    df["id_votacao"] = id_votacao
    df["id_deputado"] = df["deputado_"].apply(lambda d: d["id"])
    df["data_registro"] = pd.to_datetime(df["dataRegistroVoto"], errors="coerce")
    return df.rename(columns={"tipoVoto": "tipo_voto"})[
        ["id_votacao", "id_deputado", "tipo_voto", "data_registro"]
    ]


def _limpar_cnpj_cpf(valor: str | None) -> str | None:
    if valor is None:
        return None
    return re.sub(r"\D", "", valor)


def _gerar_id_despesa(id_deputado: int, cod_documento: str, num_documento: str, parcela: int, valor_liquido: float) -> str:
    chave = f"{id_deputado}|{cod_documento}|{num_documento}|{parcela}|{valor_liquido}"
    return hashlib.md5(chave.encode("utf-8")).hexdigest()


def transformar_despesas(dados: list[dict[str, Any]], id_deputado: int) -> pd.DataFrame:
    df = pd.DataFrame(dados)
    if df.empty:
        return pd.DataFrame(
            columns=[
                "id_despesa", "id_deputado", "ano", "mes", "tipo_despesa", "data_documento",
                "valor_documento", "valor_liquido", "valor_glosa", "flag_valor_negativo",
                "nome_fornecedor", "cnpj_cpf_fornecedor", "url_documento",
            ]
        )
    df["id_deputado"] = id_deputado
    df["cnpjCpfFornecedor"] = df["cnpjCpfFornecedor"].apply(_limpar_cnpj_cpf)
    df["flag_valor_negativo"] = df["valorLiquido"] < 0
    df["dataDocumento"] = pd.to_datetime(df["dataDocumento"], errors="coerce").dt.date
    df["id_despesa"] = df.apply(
        lambda linha: _gerar_id_despesa(
            id_deputado, linha["codDocumento"], linha["numDocumento"], linha["parcela"], linha["valorLiquido"]
        ),
        axis=1,
    )
    df = df.rename(
        columns={
            "tipoDespesa": "tipo_despesa",
            "dataDocumento": "data_documento",
            "valorDocumento": "valor_documento",
            "valorLiquido": "valor_liquido",
            "valorGlosa": "valor_glosa",
            "nomeFornecedor": "nome_fornecedor",
            "cnpjCpfFornecedor": "cnpj_cpf_fornecedor",
            "urlDocumento": "url_documento",
        }
    )
    return df[
        [
            "id_despesa", "id_deputado", "ano", "mes", "tipo_despesa", "data_documento",
            "valor_documento", "valor_liquido", "valor_glosa", "flag_valor_negativo",
            "nome_fornecedor", "cnpj_cpf_fornecedor", "url_documento",
        ]
    ]
