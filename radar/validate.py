import logging

import pandas as pd

logger = logging.getLogger(__name__)

INICIO_57_LEGISLATURA = pd.Timestamp("2023-02-01")


def deduplicar_por_pk(df: pd.DataFrame, pk: str) -> tuple[pd.DataFrame, int]:
    total_inicial = len(df)
    df = df.dropna(subset=[pk])
    df = df.drop_duplicates(subset=[pk], keep="last")
    descartados = total_inicial - len(df)
    if descartados:
        logger.info("deduplicar_por_pk(%s): %d linhas descartadas", pk, descartados)
    return df, descartados


def validar_proposicoes(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    resumo = {"linhas_lidas": len(df)}

    obrigatorios = ["ementa", "sigla_tipo", "data_apresentacao"]
    sem_nulos = df.dropna(subset=obrigatorios)
    resumo["descartadas_campo_obrigatorio"] = len(df) - len(sem_nulos)

    dentro_do_periodo = sem_nulos[
        (sem_nulos["data_apresentacao"] >= INICIO_57_LEGISLATURA)
        & (sem_nulos["data_apresentacao"] <= pd.Timestamp.now())
    ]
    resumo["descartadas_fora_do_periodo"] = len(sem_nulos) - len(dentro_do_periodo)
    resumo["linhas_carregadas"] = len(dentro_do_periodo)
    return dentro_do_periodo, resumo


def validar_votacoes(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    resumo = {"linhas_lidas": len(df)}
    data_como_timestamp = pd.to_datetime(df["data"])
    dentro_do_periodo = df[
        (data_como_timestamp >= INICIO_57_LEGISLATURA) & (data_como_timestamp <= pd.Timestamp.now())
    ]
    resumo["descartadas_fora_do_periodo"] = len(df) - len(dentro_do_periodo)
    resumo["linhas_carregadas"] = len(dentro_do_periodo)
    return dentro_do_periodo, resumo


def validar_despesas(df: pd.DataFrame) -> tuple[pd.DataFrame, dict[str, int]]:
    resumo = {"linhas_lidas": len(df)}
    validas = df[df["valor_documento"] > 0]
    resumo["descartadas_valor_documento_nao_positivo"] = len(df) - len(validas)
    resumo["linhas_carregadas"] = len(validas)
    return validas, resumo


def encontrar_deputados_orfaos(votos: pd.DataFrame, deputados_existentes: pd.DataFrame) -> list[int]:
    ids_existentes = set(deputados_existentes["id_deputado"])
    ids_votos = set(votos["id_deputado"])
    return sorted(ids_votos - ids_existentes)


def completar_partidos_ausentes(deputados: pd.DataFrame, partidos_existentes_ids: set[int]) -> pd.DataFrame:
    """Partidos extintos saem de /deputados mas nao aparecem mais em /partidos.
    Sem placeholder, a FK deputados.id_partido quebra a carga (confirmado em 01/12/2026)."""
    com_partido = deputados.dropna(subset=["id_partido"])
    faltantes = com_partido[~com_partido["id_partido"].isin(partidos_existentes_ids)]
    faltantes = faltantes.drop_duplicates(subset=["id_partido"])
    return pd.DataFrame(
        {
            "id_partido": faltantes["id_partido"].astype(int),
            "sigla": faltantes["sigla_partido"],
            "nome": faltantes["sigla_partido"],
        }
    ).reset_index(drop=True)
