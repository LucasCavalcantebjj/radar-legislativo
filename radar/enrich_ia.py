import difflib
import json
import logging
from pathlib import Path
from typing import Any

import anthropic
from sqlalchemy.engine import Engine
from sqlalchemy.exc import SQLAlchemyError

from radar import config, extract, load, temas

logger = logging.getLogger(__name__)

SYSTEM_PROMPT = (
    "Você é analista sênior de relações governamentais da Bússola Pública. "
    "Classifica proposições da Câmara dos Deputados para clientes corporativos "
    "(escritórios de advocacia, áreas de RelGov, associações setoriais). "
    "Seja objetivo e neutro, sem opinião política."
)

TOOL = {
    "name": "classificar_proposicao",
    "description": "Registra o tema, a relevância e o resumo executivo de uma proposição legislativa.",
    "input_schema": {
        "type": "object",
        "properties": {
            "tema": {"type": "string", "enum": temas.TEMAS},
            "relevancia": {
                "type": "string",
                "enum": ["alta", "media", "baixa"],
                "description": "Exatamente um destes valores, sem acento: alta, media ou baixa.",
            },
            "resumo_executivo": {
                "type": "string",
                "description": "Até 3 linhas, linguagem clara para executivo não advogado.",
            },
        },
        "required": ["tema", "relevancia", "resumo_executivo"],
    },
}


def montar_mensagem_usuario(proposicao: dict[str, Any]) -> str:
    ementa_detalhada = proposicao.get("ementa_detalhada") or "(nao informado)"
    keywords = proposicao.get("keywords") or "(nao informado)"
    return (
        f"Proposição: {proposicao['sigla_tipo']} {proposicao['numero']}/{proposicao['ano']}\n"
        f"Ementa: {proposicao['ementa']}\n"
        f"Detalhes: {ementa_detalhada}\n"
        f"Palavras-chave: {keywords}\n\n"
        "1. Escolha UM tema da lista permitida, o que melhor descreve o impacto principal.\n"
        "2. Relevância para empresas: alta se cria ou altera tributo, obrigação regulatória, "
        "regra trabalhista ou setor econômico inteiro; media se afeta um setor específico ou "
        "programa público; baixa se for homenagem, data comemorativa, denominação de via ou "
        "efeito apenas local.\n"
        "3. Resuma em no máximo 3 linhas, em português claro, dizendo o que muda e para quem."
    )


def calcular_custo_usd(input_tokens: int, output_tokens: int, modelo: str) -> float:
    precos = config.PRECO_IA_USD_POR_MILHAO[modelo]
    return (input_tokens * precos["input"] + output_tokens * precos["output"]) / 1_000_000


def ler_detalhe_bruto(id_proposicao: int, dir_raw: Path = extract.DIR_RAW) -> dict[str, Any]:
    caminho = dir_raw / "proposicoes_detalhe" / f"{id_proposicao}.json"
    if not caminho.exists():
        return {}
    return json.loads(caminho.read_text(encoding="utf-8"))


RELEVANCIAS = ["alta", "media", "baixa"]

# limiar de similaridade pra corrigir uma variacao da IA em vez de rejeitar. 0.7 fica entre
# o que a gente observou de erro real (>=0.76, ex: "Tributo e Fiscal" pro tema "Tributario e
# Fiscal") e a maior similaridade entre dois temas DIFERENTES de verdade em radar.temas.TEMAS
# (0.61, entre "Seguranca Publica e Justica" e "Administracao Publica e Politica") — ver
# docs/prompts.md v2.
LIMIAR_SIMILARIDADE = 0.7


def normalizar_valor(valor: str, opcoes: list[str]) -> str | None:
    if valor in opcoes:
        return valor
    melhor = max(opcoes, key=lambda o: difflib.SequenceMatcher(None, valor.lower(), o.lower()).ratio())
    similaridade = difflib.SequenceMatcher(None, valor.lower(), melhor.lower()).ratio()
    return melhor if similaridade >= LIMIAR_SIMILARIDADE else None


def classificar_proposicao(client: Any, proposicao: dict[str, Any], modelo: str) -> dict[str, Any]:
    resposta = client.messages.create(
        model=modelo,
        max_tokens=400,
        system=SYSTEM_PROMPT,
        tools=[TOOL],
        tool_choice={"type": "tool", "name": TOOL["name"]},
        messages=[{"role": "user", "content": montar_mensagem_usuario(proposicao)}],
    )
    bloco = next(b for b in resposta.content if b.type == "tool_use")
    resultado = dict(bloco.input)
    # o enum da tool nao e garantia: mesmo com tool_choice forcado, a Anthropic as vezes
    # devolve uma variacao fora da lista (achado real rodando o lote de ~900 proposicoes).
    # Corrige quando a correspondencia com um valor valido e inequivoca (normalizar_valor);
    # quando nao e, rejeita em vez de gravar lixo — tema_ia nao tem check constraint no
    # banco (so relevancia_ia tem).
    tema = normalizar_valor(resultado["tema"], temas.TEMAS)
    if tema is None:
        raise ValueError(f"tema fora do enum: {resultado['tema']!r}")
    relevancia = normalizar_valor(resultado["relevancia"], RELEVANCIAS)
    if relevancia is None:
        raise ValueError(f"relevancia fora do enum: {resultado['relevancia']!r}")
    resultado["tema"] = tema
    resultado["relevancia"] = relevancia
    return {
        **resultado,
        "input_tokens": resposta.usage.input_tokens,
        "output_tokens": resposta.usage.output_tokens,
    }


def enriquecer(
    engine: Engine, client: Any, limite: int, modelo: str = config.ANTHROPIC_MODEL, dir_raw: Path = extract.DIR_RAW
) -> dict[str, Any]:
    pendentes = load.selecionar_proposicoes_pendentes_ia(engine, extract.TIPOS_RELEVANTES, limite)
    total_input = total_output = processadas = erros = 0

    for proposicao in pendentes:
        detalhe = ler_detalhe_bruto(proposicao["id_proposicao"], dir_raw)
        entrada = {
            **proposicao,
            "ementa_detalhada": detalhe.get("ementaDetalhada"),
            "keywords": detalhe.get("keywords"),
        }
        try:
            resultado = classificar_proposicao(client, entrada, modelo)
            load.salvar_classificacao_ia(
                engine,
                proposicao["id_proposicao"],
                resultado["tema"],
                resultado["relevancia"],
                resultado["resumo_executivo"],
                modelo,
            )
        except (anthropic.APIError, SQLAlchemyError, ValueError) as erro:
            # uma proposicao com erro (ex: a IA devolveu um valor fora do enum de tema/relevancia)
            # nao pode derrubar o lote inteiro e perder o registro de custo das que ja foram
            # classificadas com sucesso antes dela.
            logger.error("Falha ao classificar proposicao %s: %s", proposicao["id_proposicao"], erro)
            erros += 1
            continue

        total_input += resultado["input_tokens"]
        total_output += resultado["output_tokens"]
        processadas += 1

    custo_usd = calcular_custo_usd(total_input, total_output, modelo)
    load.registrar_execucao_ia(engine, modelo, processadas, total_input, total_output, custo_usd)
    logger.info(
        "IA: %d classificadas, %d erros, custo US$ %.5f (%d tokens entrada, %d saida)",
        processadas, erros, custo_usd, total_input, total_output,
    )
    return {"processadas": processadas, "erros": erros, "custo_usd": custo_usd}
