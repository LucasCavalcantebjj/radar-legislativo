import json
from datetime import date

from radar import pipeline


def test_pagina_mais_recente_pega_o_arquivo_modificado_por_ultimo(tmp_path):
    antigo = tmp_path / "partidos" / "2026-11-20" / "exec1" / "pagina_0001.json"
    novo = tmp_path / "partidos" / "2026-11-27" / "exec2" / "pagina_0001.json"
    antigo.parent.mkdir(parents=True)
    novo.parent.mkdir(parents=True)
    antigo.write_text("[]")
    novo.write_text("[]")
    import os
    import time

    os.utime(antigo, (time.time() - 100, time.time() - 100))

    resultado = pipeline._pagina_mais_recente(tmp_path, "partidos")

    assert resultado == novo


def test_pagina_mais_recente_sem_arquivos_retorna_none(tmp_path):
    assert pipeline._pagina_mais_recente(tmp_path, "partidos") is None


def test_ultimo_mes_fechado_quando_referencia_e_dia_15():
    assert pipeline._ultimo_mes_fechado(date(2026, 11, 15)) == (2026, 10)


def test_ultimo_mes_fechado_quando_referencia_e_janeiro():
    assert pipeline._ultimo_mes_fechado(date(2026, 1, 10)) == (2025, 12)
