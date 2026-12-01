"""Partes puras dos scripts da extensão (sem rede e sem rodar o NSGA-II)."""
import io
import sys
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

import baixar_traces
from fuzzy_controller import VETOR_PADRAO
from otimizacao import NOMES_OBJETIVOS, NOMES_VARIAVEIS
from rodar_experimentos import SEEDS, linhas_da_execucao, markdown_resumo, resumir


def test_link_ftp_da_pagina_vira_https(monkeypatch):
    html = b'<A HREF="ftp://ita.ee.lbl.gov/traces/WorldCup/wc_day78_1.gz">wc_day78_1.gz</A>'
    monkeypatch.setattr(baixar_traces, "_abrir", lambda url: io.BytesIO(html))
    link = baixar_traces.link_na_pagina("pagina", "wc_day78_1.gz")
    assert link == "https://ita.ee.lbl.gov/traces/WorldCup/wc_day78_1.gz"
    with pytest.raises(RuntimeError):
        baixar_traces.link_na_pagina("pagina", "wc_day99_1.gz")


def test_sao_cinco_seeds_distintas():
    assert len(set(SEEDS)) == 5


def _frente(pontos):
    frente = pd.DataFrame([VETOR_PADRAO] * len(pontos), columns=NOMES_VARIAVEIS)
    frente[NOMES_OBJETIVOS] = pontos
    return frente


def test_resumo_agrega_media_desvio_melhor_e_pior():
    baseline = {"slo_violations": 0.2, "cost": 200.0}
    linhas = linhas_da_execucao("nasa", 1, _frente([[0.1, 100]]), baseline)
    linhas += linhas_da_execucao("nasa", 2, _frente([[0.3, 300]]), baseline)
    resumo = resumir(pd.DataFrame(linhas))

    assert resumo["solucao"].nunique() == 4
    custo = resumo[(resumo.solucao == "melhor_custo") & (resumo.metrica == "custo")].iloc[0]
    assert (custo["n"], custo["media"], custo["melhor"], custo["pior"]) == (2, 200, 100, 300)
    assert custo["desvio"] == pytest.approx(141.42, abs=0.01)
    soma = resumo[(resumo.solucao == "melhor_slo") & (resumo.metrica == "rpd_soma")].iloc[0]
    assert (soma["melhor"], soma["pior"]) == (pytest.approx(-100), pytest.approx(100))

    texto = markdown_resumo(resumo)
    for trecho in ["Média ± desvio padrão", "Melhor execução", "Pior execução", "Nasa", "200.00 ± 141.42"]:
        assert trecho in texto
