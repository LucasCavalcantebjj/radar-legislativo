from radar import temas


def test_temas_tem_doze_temas_fixos():
    assert len(temas.TEMAS) == 12


def test_temas_criticos_sao_subconjunto_de_temas():
    assert set(temas.TEMAS_CRITICOS) <= set(temas.TEMAS)


def test_tecnologia_dados_e_ia_e_tema_critico():
    assert "Tecnologia, Dados e IA" in temas.TEMAS_CRITICOS
