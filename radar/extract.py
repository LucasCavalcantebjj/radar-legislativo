import calendar
import json
import logging
from datetime import date, timedelta
from pathlib import Path
from typing import Any

import requests

from radar import api_client

logger = logging.getLogger(__name__)

DIR_RAW = Path("data/raw")
TIPOS_RELEVANTES = ("PL", "PLP", "PEC", "MPV", "PDL")


def _caminho_pagina(entidade: str, data_referencia: date, execucao_id: str, dir_raw: Path) -> Path:
    return dir_raw / entidade / data_referencia.isoformat() / execucao_id / "pagina_0001.json"


def _gravar_bruto(caminho: Path, dados: Any) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    quantidade = len(dados) if isinstance(dados, list) else 1
    logger.info("Gravado %s (%d registros)", caminho, quantidade)
    return caminho


def filtrar_tipos_relevantes(proposicoes: list[dict[str, Any]]) -> list[dict[str, Any]]:
    return [p for p in proposicoes if p["siglaTipo"] in TIPOS_RELEVANTES]


def _somar_meses(referencia: date, meses: int) -> date:
    mes_total = referencia.month - 1 + meses
    ano = referencia.year + mes_total // 12
    mes = mes_total % 12 + 1
    dia = min(referencia.day, calendar.monthrange(ano, mes)[1])
    return date(ano, mes, dia)


def extrair_partidos(
    sessao: requests.Session, execucao_id: str, data_referencia: date, dir_raw: Path = DIR_RAW
) -> Path:
    dados = api_client.get_all(sessao, "partidos")
    return _gravar_bruto(_caminho_pagina("partidos", data_referencia, execucao_id, dir_raw), dados)


def extrair_deputados(
    sessao: requests.Session,
    execucao_id: str,
    data_referencia: date,
    dir_raw: Path = DIR_RAW,
    id_legislatura: int = 57,
) -> Path:
    dados = api_client.get_all(sessao, "deputados", {"idLegislatura": id_legislatura})
    return _gravar_bruto(_caminho_pagina("deputados", data_referencia, execucao_id, dir_raw), dados)


def extrair_proposicoes(
    sessao: requests.Session,
    execucao_id: str,
    data_inicio: date,
    data_fim: date,
    dir_raw: Path = DIR_RAW,
) -> Path:
    dados = api_client.get_all(
        sessao,
        "proposicoes",
        {
            "dataApresentacaoInicio": data_inicio.isoformat(),
            "dataApresentacaoFim": data_fim.isoformat(),
        },
    )
    return _gravar_bruto(_caminho_pagina("proposicoes", data_fim, execucao_id, dir_raw), dados)


def extrair_votacoes(
    sessao: requests.Session,
    execucao_id: str,
    data_inicio: date,
    data_fim: date,
    dir_raw: Path = DIR_RAW,
) -> Path:
    """Busca votações em janelas de no máximo 3 meses, limite da API, e agrega o resultado."""
    dados: list[dict[str, Any]] = []
    inicio_janela = data_inicio
    while inicio_janela <= data_fim:
        fim_janela = min(_somar_meses(inicio_janela, 3) - timedelta(days=1), data_fim)
        dados.extend(
            api_client.get_all(
                sessao,
                "votacoes",
                {"dataInicio": inicio_janela.isoformat(), "dataFim": fim_janela.isoformat()},
            )
        )
        inicio_janela = fim_janela + timedelta(days=1)
    return _gravar_bruto(_caminho_pagina("votacoes", data_fim, execucao_id, dir_raw), dados)


def extrair_proposicao_detalhe(
    sessao: requests.Session, id_proposicao: int, dir_raw: Path = DIR_RAW
) -> Path:
    dados = api_client.get_one(sessao, f"proposicoes/{id_proposicao}")
    return _gravar_bruto(dir_raw / "proposicoes_detalhe" / f"{id_proposicao}.json", dados)


def extrair_proposicao_autores(
    sessao: requests.Session, id_proposicao: int, dir_raw: Path = DIR_RAW
) -> Path:
    dados = api_client.get_all(sessao, f"proposicoes/{id_proposicao}/autores", paginar=False)
    return _gravar_bruto(dir_raw / "proposicoes_autores" / f"{id_proposicao}.json", dados)


def extrair_proposicao_temas(
    sessao: requests.Session, id_proposicao: int, dir_raw: Path = DIR_RAW
) -> Path:
    dados = api_client.get_all(sessao, f"proposicoes/{id_proposicao}/temas", paginar=False)
    return _gravar_bruto(dir_raw / "proposicoes_temas" / f"{id_proposicao}.json", dados)


def extrair_votos(sessao: requests.Session, id_votacao: str, dir_raw: Path = DIR_RAW) -> Path:
    dados = api_client.get_all(sessao, f"votacoes/{id_votacao}/votos", paginar=False)
    return _gravar_bruto(dir_raw / "votos" / f"{id_votacao}.json", dados)


def extrair_despesas(
    sessao: requests.Session, id_deputado: int, ano: int, mes: int, dir_raw: Path = DIR_RAW
) -> Path:
    dados = api_client.get_all(sessao, f"deputados/{id_deputado}/despesas", {"ano": ano, "mes": mes})
    return _gravar_bruto(dir_raw / "despesas" / f"{ano}-{mes:02d}" / f"{id_deputado}.json", dados)
