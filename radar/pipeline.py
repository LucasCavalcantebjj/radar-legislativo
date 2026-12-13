import argparse
import json
import logging
import uuid
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import anthropic
import pandas as pd
import requests

from radar import api_client, config, enrich_ia, extract, load, transform, validate

logger = logging.getLogger(__name__)


def _ler_json(caminho: Path) -> Any:
    return json.loads(caminho.read_text(encoding="utf-8"))


def _pagina_mais_recente(dir_raw: Path, entidade: str) -> Path | None:
    arquivos = list((dir_raw / entidade).rglob("pagina_0001.json"))
    if not arquivos:
        return None
    return max(arquivos, key=lambda p: p.stat().st_mtime)


def _ultimo_mes_fechado(referencia: date) -> tuple[int, int]:
    primeiro_dia_do_mes = referencia.replace(day=1)
    mes_anterior = primeiro_dia_do_mes - timedelta(days=1)
    return mes_anterior.year, mes_anterior.month


def calcular_intervalo_incremental(
    ultima_data_fim: date | None,
    hoje: date,
    sobreposicao_dias: int = 2,
    janela_inicial_dias: int = 7,
    janela_maxima_dias: int = 30,
) -> tuple[date, date]:
    """janela_maxima_dias evita que um runner fora do ar por muito tempo tente extrair o
    periodo inteiro de uma vez (a janela some do raciocinio por semanas e nunca completa)."""
    if ultima_data_fim is None:
        data_inicio = hoje - timedelta(days=janela_inicial_dias)
    else:
        data_inicio = ultima_data_fim - timedelta(days=sobreposicao_dias)
    data_inicio = max(data_inicio, hoje - timedelta(days=janela_maxima_dias))
    return data_inicio, hoje


def _ignorar_404(descricao: str, id_item: Any, func, *args) -> None:
    """Itens individuais (detalhe/autores/temas/votos/despesas) podem 404 por dado malformado
    na API (confirmado em produção, votacao 2420059-21/votos); isso nao pode abortar o lote."""
    try:
        func(*args)
    except requests.exceptions.HTTPError as erro:
        if erro.response is not None and erro.response.status_code == 404:
            logger.warning("404 ignorado em %s id=%s: %s", descricao, id_item, erro)
        else:
            raise


def extrair(execucao_id: str, data_inicio: date, data_fim: date, dir_raw: Path = extract.DIR_RAW) -> None:
    sessao = api_client.criar_sessao()
    extract.extrair_partidos(sessao, execucao_id, data_fim, dir_raw)
    caminho_deputados = extract.extrair_deputados(sessao, execucao_id, data_fim, dir_raw)
    caminho_proposicoes = extract.extrair_proposicoes(sessao, execucao_id, data_inicio, data_fim, dir_raw)
    caminho_votacoes = extract.extrair_votacoes(sessao, execucao_id, data_inicio, data_fim, dir_raw)

    relevantes = extract.filtrar_tipos_relevantes(_ler_json(caminho_proposicoes))
    for proposicao in relevantes:
        _ignorar_404("proposicao_detalhe", proposicao["id"], extract.extrair_proposicao_detalhe, sessao, proposicao["id"], dir_raw)
        _ignorar_404("proposicao_autores", proposicao["id"], extract.extrair_proposicao_autores, sessao, proposicao["id"], dir_raw)
        _ignorar_404("proposicao_temas", proposicao["id"], extract.extrair_proposicao_temas, sessao, proposicao["id"], dir_raw)

    for votacao in _ler_json(caminho_votacoes):
        _ignorar_404("votos", votacao["id"], extract.extrair_votos, sessao, votacao["id"], dir_raw)

    ano_fechado, mes_fechado = _ultimo_mes_fechado(data_fim)
    for deputado in _ler_json(caminho_deputados):
        _ignorar_404("despesas", deputado["id"], extract.extrair_despesas, sessao, deputado["id"], ano_fechado, mes_fechado, dir_raw)


def _transformar_e_carregar_partidos(engine, dir_raw: Path) -> tuple[pd.DataFrame | None, dict[str, Any]]:
    caminho = _pagina_mais_recente(dir_raw, "partidos")
    if not caminho:
        return None, {}
    df = transform.transformar_partidos(_ler_json(caminho))
    load.carregar_partidos(engine, df)
    return df, {"linhas_carregadas": len(df)}


def _transformar_e_carregar_deputados(
    engine, dir_raw: Path, partidos_df: pd.DataFrame | None
) -> tuple[pd.DataFrame | None, dict[str, Any]]:
    caminho = _pagina_mais_recente(dir_raw, "deputados")
    if not caminho:
        return None, {}
    df = transform.transformar_deputados(_ler_json(caminho))
    df, descartados = validate.deduplicar_por_pk(df, pk="id_deputado")

    # Sem partidos_df (ex: --reprocessar sem o raw de /partidos nessa execucao) nao da
    # pra saber quais partidos ja existem no banco — tratar todos como "extintos" e
    # sobrescrever nome/sigla seria pior que nao fazer nada (achado da revisao do Bloco 2).
    if partidos_df is not None:
        placeholders = validate.completar_partidos_ausentes(df, set(partidos_df["id_partido"]))
        if not placeholders.empty:
            logger.warning("Partidos extintos sem registro em /partidos, inserindo placeholder: %s", placeholders["id_partido"].tolist())
            load.carregar_partidos(engine, placeholders)

    load.carregar_deputados(engine, df)
    return df, {"linhas_carregadas": len(df), "descartadas_duplicadas_ou_nulas": descartados}


def _transformar_e_carregar_proposicoes(engine, dir_raw: Path, deputados_df: pd.DataFrame | None) -> dict[str, Any]:
    caminho_listagem = _pagina_mais_recente(dir_raw, "proposicoes")
    if not caminho_listagem:
        return {}
    relevantes_ids = [p["id"] for p in extract.filtrar_tipos_relevantes(_ler_json(caminho_listagem))]

    detalhes, temas_por_id, autores_dfs, autores_raw = [], {}, [], []
    for id_prop in relevantes_ids:
        caminho_detalhe = dir_raw / "proposicoes_detalhe" / f"{id_prop}.json"
        tem_detalhe = caminho_detalhe.exists()
        if tem_detalhe:
            detalhes.append(_ler_json(caminho_detalhe))

        caminho_temas = dir_raw / "proposicoes_temas" / f"{id_prop}.json"
        if caminho_temas.exists():
            temas_por_id[id_prop] = [t["tema"] for t in _ler_json(caminho_temas)]

        # autores depende da proposicao ja existir em `proposicoes` (FK); se o detalhe
        # 404ou na extracao, carregar os autores quebraria o upsert do lote inteiro
        # (achado da revisao do Bloco 2).
        caminho_autores = dir_raw / "proposicoes_autores" / f"{id_prop}.json"
        if tem_detalhe and caminho_autores.exists():
            dados_autores = transform.filtrar_autores_deputados(_ler_json(caminho_autores))
            autores_raw.extend(dados_autores)
            autores_dfs.append(transform.transformar_proposicao_autores(dados_autores, id_prop))

    resumo: dict[str, Any] = {}
    if detalhes:
        df_prop, resumo_validacao = validate.validar_proposicoes(transform.transformar_proposicoes(detalhes, temas_por_id))
        load.carregar_proposicoes(engine, df_prop)
        resumo["proposicoes"] = resumo_validacao

    if autores_dfs:
        ids_existentes = set(deputados_df["id_deputado"]) if deputados_df is not None else set()
        faltantes = validate.deputados_faltantes_de_autores(autores_raw, ids_existentes)
        if not faltantes.empty:
            logger.warning("Autores fora da legislatura 57, inserindo linha minima: %s", faltantes["id_deputado"].tolist())
            load.carregar_deputados(engine, faltantes)

        df_autores = pd.concat(autores_dfs, ignore_index=True)
        df_autores, descartados_autores = validate.deduplicar_por_pk(df_autores, pk=["id_proposicao", "id_deputado"])
        load.carregar_proposicao_autores(engine, df_autores)
        resumo["proposicao_autores"] = {"linhas_carregadas": len(df_autores), "descartadas_duplicadas": descartados_autores}

    return resumo


def _transformar_e_carregar_votacoes_e_votos(
    engine, dir_raw: Path, deputados_df: pd.DataFrame | None, partidos_df: pd.DataFrame | None
) -> dict[str, Any]:
    caminho_vot = _pagina_mais_recente(dir_raw, "votacoes")
    if not caminho_vot:
        return {}

    dados_vot = _ler_json(caminho_vot)
    df_vot, resumo_vot = validate.validar_votacoes(transform.transformar_votacoes(dados_vot))
    load.carregar_votacoes(engine, df_vot)

    votos_dfs, todos_votos_raw = [], []
    for votacao in dados_vot:
        caminho_votos = dir_raw / "votos" / f"{votacao['id']}.json"
        if caminho_votos.exists():
            dados_votos = _ler_json(caminho_votos)
            if dados_votos:
                todos_votos_raw.extend(dados_votos)
                votos_dfs.append(transform.transformar_votos(dados_votos, votacao["id"]))

    resumo: dict[str, Any] = {"votacoes": resumo_vot}
    if votos_dfs:
        ids_existentes = set(deputados_df["id_deputado"]) if deputados_df is not None else set()
        faltantes = validate.deputados_de_votos_ausentes(todos_votos_raw, ids_existentes)
        if not faltantes.empty:
            logger.warning("Deputados orfaos em votos, inserindo linha completa: %s", faltantes["id_deputado"].tolist())
            if partidos_df is not None:
                partidos_faltantes = validate.completar_partidos_ausentes(faltantes, set(partidos_df["id_partido"]))
                if not partidos_faltantes.empty:
                    load.carregar_partidos(engine, partidos_faltantes)
            load.carregar_deputados(engine, faltantes)

        df_votos = pd.concat(votos_dfs, ignore_index=True)
        df_votos, descartados_votos = validate.deduplicar_por_pk(df_votos, pk=["id_votacao", "id_deputado"])
        load.carregar_votos(engine, df_votos)
        resumo["votos"] = {"linhas_carregadas": len(df_votos), "descartadas_duplicadas": descartados_votos}

    return resumo


def _transformar_e_carregar_despesas(engine, dir_raw: Path, deputados_df: pd.DataFrame | None) -> dict[str, Any]:
    dir_despesas = dir_raw / "despesas"
    if not dir_despesas.exists():
        return {}

    despesas_dfs, ids_despesas = [], set()
    for pasta_mes in dir_despesas.iterdir():
        for arquivo in pasta_mes.glob("*.json"):
            id_deputado = int(arquivo.stem)
            ids_despesas.add(id_deputado)
            despesas_dfs.append(transform.transformar_despesas(_ler_json(arquivo), id_deputado=id_deputado))

    if not despesas_dfs:
        return {}

    # despesas.id_deputado tem FK pra deputados; um deputado que saiu da base entre duas
    # execucoes deixa o arquivo antigo em disco e quebraria o upsert sem placeholder
    # (mesmo padrao de proposicao_autores/votos, achado da revisao do Bloco 2).
    ids_existentes = set(deputados_df["id_deputado"]) if deputados_df is not None else set()
    faltantes = validate.deputados_faltantes_de_despesas(ids_despesas, ids_existentes)
    if not faltantes.empty:
        logger.warning("Deputados orfaos em despesas, inserindo placeholder: %s", faltantes["id_deputado"].tolist())
        load.carregar_deputados(engine, faltantes)

    df_despesas, resumo = validate.validar_despesas(pd.concat(despesas_dfs, ignore_index=True))
    load.carregar_despesas(engine, df_despesas)
    return {"despesas": resumo}


def reprocessar(engine, dir_raw: Path = extract.DIR_RAW) -> dict[str, Any]:
    """Transforma e carrega a partir do raw em disco, sem chamar a API da Camara."""
    partidos_df, resumo_partidos = _transformar_e_carregar_partidos(engine, dir_raw)
    resumo: dict[str, Any] = {"partidos": resumo_partidos}

    deputados_df, resumo_deputados = _transformar_e_carregar_deputados(engine, dir_raw, partidos_df)
    resumo["deputados"] = resumo_deputados

    resumo.update(_transformar_e_carregar_proposicoes(engine, dir_raw, deputados_df))
    resumo.update(_transformar_e_carregar_votacoes_e_votos(engine, dir_raw, deputados_df, partidos_df))
    resumo.update(_transformar_e_carregar_despesas(engine, dir_raw, deputados_df))
    return resumo


def executar_incremental(engine, hoje: date | None = None) -> dict[str, Any]:
    """Falha registra status='erro' (ultima_execucao_sucesso so considera 'sucesso', entao
    isso nao afeta o watermark) e repropaga; se o proprio registro falhar (ex: banco fora
    do ar), o erro original nao pode ser mascarado."""
    hoje = hoje or date.today()
    ultima_data_fim = load.ultima_execucao_sucesso(engine)
    data_inicio, data_fim = calcular_intervalo_incremental(ultima_data_fim, hoje)
    execucao_id = uuid.uuid4().hex[:8]

    try:
        extrair(execucao_id, data_inicio, data_fim)
        resumo = reprocessar(engine)
        resumo["ia"] = executar_ia(engine, config.IA_MAX_PROPOSICOES)
    except Exception as erro:
        try:
            load.registrar_execucao(
                engine, status="erro", data_inicio=data_inicio, data_fim=data_fim, detalhes={"erro": str(erro)}
            )
        except Exception:
            logger.exception("Falha ao registrar a execucao com erro")
        raise

    load.registrar_execucao(engine, status="sucesso", data_inicio=data_inicio, data_fim=data_fim, detalhes=resumo)
    return resumo


def executar_ia(engine, limite: int) -> dict[str, Any]:
    client = anthropic.Anthropic(api_key=config.ANTHROPIC_API_KEY)
    return enrich_ia.enriquecer(engine, client, limite)


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    parser = argparse.ArgumentParser(description="Pipeline do Radar Legislativo")
    parser.add_argument("--dias", type=int, help="Extrai e carrega os ultimos N dias")
    parser.add_argument("--inicio", type=str, help="Data de inicio (AAAA-MM-DD)")
    parser.add_argument("--fim", type=str, help="Data de fim (AAAA-MM-DD)")
    parser.add_argument("--incremental", action="store_true", help="Usa a ultima execucao registrada como inicio")
    parser.add_argument("--reprocessar", action="store_true", help="Transforma e carrega o raw existente, sem API")
    parser.add_argument("--so-ia", action="store_true", help="Roda so a classificacao de IA sobre proposicoes pendentes")
    parser.add_argument("--limite", type=int, default=config.IA_MAX_PROPOSICOES, help="Limite de proposicoes para a IA classificar")
    args = parser.parse_args()

    engine = load.criar_engine(config.DATABASE_URL)
    execucao_id = uuid.uuid4().hex[:8]
    hoje = date.today()

    if args.reprocessar:
        resumo = reprocessar(engine)
        logger.info("Resumo da execucao %s: %s", execucao_id, resumo)
        load.registrar_execucao(engine, status="sucesso", data_inicio=hoje, data_fim=hoje, detalhes=resumo)
    elif args.incremental:
        resumo = executar_incremental(engine)
        logger.info("Resumo da execucao incremental: %s", resumo)
    elif args.so_ia:
        resumo = executar_ia(engine, args.limite)
        logger.info("Resumo da IA: %s", resumo)
    else:
        if args.dias:
            data_inicio, data_fim = hoje - timedelta(days=args.dias), hoje
        elif args.inicio and args.fim:
            data_inicio, data_fim = date.fromisoformat(args.inicio), date.fromisoformat(args.fim)
        else:
            parser.error("informe --dias, --inicio/--fim, --incremental, --reprocessar ou --so-ia")
            return

        extrair(execucao_id, data_inicio, data_fim)
        resumo = reprocessar(engine)
        logger.info("Resumo da execucao %s: %s", execucao_id, resumo)
        load.registrar_execucao(engine, status="sucesso", data_inicio=data_inicio, data_fim=data_fim, detalhes=resumo)


if __name__ == "__main__":
    main()
