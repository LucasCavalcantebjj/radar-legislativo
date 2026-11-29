import logging
import os
import time
from typing import Any

import requests

logger = logging.getLogger(__name__)

BASE_URL = os.getenv("CAMARA_BASE_URL", "https://dadosabertos.camara.leg.br/api/v2")
TIMEOUT_SEGUNDOS = 30
MAX_TENTATIVAS = 4
SLEEP_ENTRE_REQUISICOES = 0.3


def criar_sessao() -> requests.Session:
    sessao = requests.Session()
    sessao.headers.update({"Accept": "application/json"})
    return sessao


def request_with_retry(
    sessao: requests.Session, url: str, params: dict[str, Any] | None = None
) -> requests.Response:
    for tentativa in range(1, MAX_TENTATIVAS + 1):
        try:
            resposta = sessao.get(url, params=params, timeout=TIMEOUT_SEGUNDOS)
        except (requests.exceptions.Timeout, requests.exceptions.ConnectionError):
            if tentativa == MAX_TENTATIVAS:
                raise
            time.sleep(2 ** (tentativa - 1))
            continue

        if resposta.status_code == 429 or 500 <= resposta.status_code < 600:
            if tentativa == MAX_TENTATIVAS:
                resposta.raise_for_status()
            time.sleep(2 ** (tentativa - 1))
            continue

        if not resposta.ok:
            logger.error("Erro %s em %s", resposta.status_code, url)
        resposta.raise_for_status()
        return resposta

    raise RuntimeError("tentativas esgotadas sem resposta nem excecao")


def get_one(sessao: requests.Session, path: str, params: dict[str, Any] | None = None) -> dict[str, Any]:
    url = f"{BASE_URL}/{path}"
    resposta = request_with_retry(sessao, url, params)
    time.sleep(SLEEP_ENTRE_REQUISICOES)
    return resposta.json()["dados"]


def get_all(
    sessao: requests.Session,
    path: str,
    params: dict[str, Any] | None = None,
    paginar: bool = True,
) -> list[dict[str, Any]]:
    """paginar=False para sub-recursos (ex: /autores, /temas, /votos) que não aceitam `itens`."""
    url = f"{BASE_URL}/{path}"
    params = {**(params or {}), "itens": 100} if paginar else params
    dados: list[dict[str, Any]] = []

    while url:
        resposta = request_with_retry(sessao, url, params)
        corpo = resposta.json()
        dados.extend(corpo["dados"])
        url = next((link["href"] for link in corpo.get("links", []) if link["rel"] == "next"), None)
        params = None
        time.sleep(SLEEP_ENTRE_REQUISICOES)

    return dados
