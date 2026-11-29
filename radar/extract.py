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


def _caminho_pagina(entidade: str, data_referencia: date, execucao_id: str, dir_raw: Path) -> Path:
    return dir_raw / entidade / data_referencia.isoformat() / execucao_id / "pagina_0001.json"


def _gravar_bruto(caminho: Path, dados: list[dict[str, Any]]) -> Path:
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(json.dumps(dados, ensure_ascii=False, indent=2), encoding="utf-8")
    logger.info("Gravado %s (%d registros)", caminho, len(dados))
    return caminho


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
