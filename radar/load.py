import logging
from datetime import date

import pandas as pd
from sqlalchemy import bindparam, text
from sqlalchemy.dialects.postgresql import ARRAY, TEXT
from sqlalchemy.engine import Engine

logger = logging.getLogger(__name__)


def criar_engine(database_url: str) -> Engine:
    from sqlalchemy import create_engine

    return create_engine(database_url, pool_pre_ping=True)


def _upsert(engine: Engine, df: pd.DataFrame, tabela: str, pk: list[str], dtype: dict | None = None) -> None:
    if df.empty:
        logger.info("upsert %s: nenhuma linha para carregar", tabela)
        return

    staging = f"staging_{tabela}"
    colunas = list(df.columns)
    colunas_sql = ", ".join(f'"{c}"' for c in colunas)
    pk_sql = ", ".join(f'"{c}"' for c in pk)
    set_clause = ", ".join(f'"{c}" = excluded."{c}"' for c in colunas if c not in pk)

    with engine.begin() as conn:
        df.to_sql(staging, conn, if_exists="replace", index=False, dtype=dtype)
        conflito = f"ON CONFLICT ({pk_sql}) DO UPDATE SET {set_clause}" if set_clause else f"ON CONFLICT ({pk_sql}) DO NOTHING"
        conn.execute(
            text(f'INSERT INTO "{tabela}" ({colunas_sql}) SELECT {colunas_sql} FROM "{staging}" {conflito}')
        )
        conn.execute(text(f'DROP TABLE "{staging}"'))
    logger.info("upsert %s: %d linhas processadas", tabela, len(df))


def carregar_partidos(engine: Engine, df: pd.DataFrame) -> None:
    _upsert(engine, df, "partidos", pk=["id_partido"])


def carregar_deputados(engine: Engine, df: pd.DataFrame) -> None:
    _upsert(engine, df, "deputados", pk=["id_deputado"])


def carregar_proposicoes(engine: Engine, df: pd.DataFrame) -> None:
    """Nunca sobrescreve as colunas *_ia: elas nem fazem parte do DataFrame de transform.py."""
    _upsert(engine, df, "proposicoes", pk=["id_proposicao"], dtype={"temas_camara": ARRAY(TEXT)})


def carregar_proposicao_autores(engine: Engine, df: pd.DataFrame) -> None:
    _upsert(engine, df, "proposicao_autores", pk=["id_proposicao", "id_deputado"])


def carregar_votacoes(engine: Engine, df: pd.DataFrame) -> None:
    _upsert(engine, df, "votacoes", pk=["id_votacao"])


def carregar_votos(engine: Engine, df: pd.DataFrame) -> None:
    _upsert(engine, df, "votos", pk=["id_votacao", "id_deputado"])


def carregar_despesas(engine: Engine, df: pd.DataFrame) -> None:
    _upsert(engine, df, "despesas", pk=["id_despesa"])


def ultima_execucao_sucesso(engine: Engine) -> date | None:
    with engine.begin() as conn:
        resultado = conn.execute(
            text("select max(data_fim) from pipeline_execucoes where status = 'sucesso'")
        ).scalar()
    if resultado is None:
        return None
    return resultado if isinstance(resultado, date) else date.fromisoformat(resultado)


def selecionar_proposicoes_pendentes_ia(
    engine: Engine, tipos_relevantes: tuple[str, ...], limite: int
) -> list[dict]:
    with engine.begin() as conn:
        linhas = conn.execute(
            text(
                """
                select id_proposicao, sigla_tipo, numero, ano, ementa
                from proposicoes
                where tema_ia is null and sigla_tipo in :tipos
                order by data_apresentacao desc
                limit :limite
                """
            ).bindparams(bindparam("tipos", expanding=True)),
            {"tipos": list(tipos_relevantes), "limite": limite},
        )
        return [dict(linha._mapping) for linha in linhas]


def salvar_classificacao_ia(
    engine: Engine, id_proposicao: int, tema: str, relevancia: str, resumo: str, modelo: str
) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                update proposicoes
                set tema_ia = :tema, relevancia_ia = :relevancia, resumo_ia = :resumo,
                    ia_modelo = :modelo, ia_processado_em = current_timestamp
                where id_proposicao = :id_proposicao
                """
            ),
            {
                "tema": tema,
                "relevancia": relevancia,
                "resumo": resumo,
                "modelo": modelo,
                "id_proposicao": id_proposicao,
            },
        )


def registrar_execucao_ia(
    engine: Engine, modelo: str, qtd_proposicoes: int, input_tokens: int, output_tokens: int, custo_usd: float
) -> None:
    with engine.begin() as conn:
        conn.execute(
            text(
                """
                insert into ia_execucoes (modelo, qtd_proposicoes, input_tokens, output_tokens, custo_usd)
                values (:modelo, :qtd_proposicoes, :input_tokens, :output_tokens, :custo_usd)
                """
            ),
            {
                "modelo": modelo,
                "qtd_proposicoes": qtd_proposicoes,
                "input_tokens": input_tokens,
                "output_tokens": output_tokens,
                "custo_usd": custo_usd,
            },
        )


def registrar_execucao(
    engine: Engine, status: str, data_inicio, data_fim, detalhes: dict, finalizado_em=None
) -> None:
    import json

    with engine.begin() as conn:
        conn.execute(
            text(
                """
                insert into pipeline_execucoes (status, data_inicio, data_fim, detalhes, finalizado_em)
                values (:status, :data_inicio, :data_fim, :detalhes, :finalizado_em)
                """
            ),
            {
                "status": status,
                "data_inicio": data_inicio,
                "data_fim": data_fim,
                "detalhes": json.dumps(detalhes, default=str),
                "finalizado_em": finalizado_em,
            },
        )
