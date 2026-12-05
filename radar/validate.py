import logging

import pandas as pd

logger = logging.getLogger(__name__)

INICIO_57_LEGISLATURA = pd.Timestamp("2023-02-01")


def deduplicar_por_pk(df: pd.DataFrame, pk: str | list[str]) -> tuple[pd.DataFrame, int]:
    colunas = [pk] if isinstance(pk, str) else list(pk)
    total_inicial = len(df)
    df = df.dropna(subset=colunas)
    df = df.drop_duplicates(subset=colunas, keep="last")
    descartados = total_inicial - len(df)
    if descartados:
        logger.info("deduplicar_por_pk(%s): %d linhas descartadas", colunas, descartados)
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


_COLUNAS_DEPUTADOS = ["id_deputado", "nome", "id_partido", "sigla_partido", "sigla_uf", "id_legislatura", "url_foto", "email"]


def deputados_faltantes_de_autores(dados_autores: list[dict], ids_existentes: set[int]) -> pd.DataFrame:
    """/proposicoes/{id}/autores so tem uri+nome: autores fora da legislatura 57 viram
    linha minima na dimensao (partido/uf ficam nulos), em vez de quebrar a FK (confirmado 01/12/2026)."""
    vistos: set[int] = set()
    linhas = []
    for autor in dados_autores:
        id_dep = int(autor["uri"].rstrip("/").split("/")[-1])
        if id_dep in ids_existentes or id_dep in vistos:
            continue
        vistos.add(id_dep)
        linhas.append({
            "id_deputado": id_dep, "nome": autor["nome"], "id_partido": None,
            "sigla_partido": None, "sigla_uf": None, "id_legislatura": None,
            "url_foto": None, "email": None,
        })
    df = pd.DataFrame(linhas, columns=_COLUNAS_DEPUTADOS)
    if not df.empty:
        # Int64 nullable: coluna so-nula ficaria "object"/TEXT no to_sql e quebraria a FK (id_partido e integer).
        df["id_partido"] = df["id_partido"].astype("Int64")
        df["id_legislatura"] = df["id_legislatura"].astype("Int64")
    return df


def deputados_de_votos_ausentes(dados_votos: list[dict], ids_existentes: set[int]) -> pd.DataFrame:
    """votos traz o objeto deputado_ completo, então dá para montar uma linha cheia (nao so placeholder)."""
    from radar import transform

    vistos: set[int] = set()
    completos = []
    for voto in dados_votos:
        deputado = voto["deputado_"]
        if deputado["id"] in ids_existentes or deputado["id"] in vistos:
            continue
        vistos.add(deputado["id"])
        completos.append(deputado)
    if not completos:
        return pd.DataFrame(columns=_COLUNAS_DEPUTADOS)
    return transform.transformar_deputados(completos)


def deputados_faltantes_de_despesas(ids_despesas: set[int], ids_existentes: set[int]) -> pd.DataFrame:
    """despesas/{ano-mes}/{id_deputado}.json nao e podado quando o deputado sai da base;
    sem placeholder, a FK despesas.id_deputado quebra o upsert (achado da revisao do
    Bloco 2). Ao contrario de autores/votos, despesas nao traz nome do deputado, so o id
    no nome do arquivo — por isso o nome aqui e so um rotulo generico."""
    faltantes = sorted(ids_despesas - ids_existentes)
    df = pd.DataFrame(
        {
            "id_deputado": faltantes,
            "nome": [f"Deputado {id_dep} (nao encontrado em /deputados)" for id_dep in faltantes],
            "id_partido": None, "sigla_partido": None, "sigla_uf": None,
            "id_legislatura": None, "url_foto": None, "email": None,
        },
        columns=_COLUNAS_DEPUTADOS,
    )
    if not df.empty:
        df["id_partido"] = df["id_partido"].astype("Int64")
        df["id_legislatura"] = df["id_legislatura"].astype("Int64")
    return df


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
