import json

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd
import pytest
from skfuzzy.control.exceptions import EmptyMembershipError

from environment import ConfigAmbiente
from fuzzy_controller import VETOR_PADRAO, controlador_padrao, params_to_controller, repair, validar
from otimizacao import (
    LIMITE_INFERIOR,
    LIMITE_SUPERIOR,
    NOMES_OBJETIVOS,
    NOMES_VARIAVEIS,
    AutoscalerProblem,
    RepairFuzzy,
    extrair_solucoes,
    plotar_pareto,
    rodar_nsga2,
    rpd,
)
from simulation import avaliar

# série curta: cada avaliação custa uma fração de segundo
CONFIG_CURTA = ConfigAmbiente(serie_chegadas=np.concatenate([np.full(5, 25.0), np.full(10, 90.0), np.full(5, 20.0)]))


def test_limites_sao_os_dominios_das_variaveis_fuzzy():
    assert len(NOMES_VARIAVEIS) == len(LIMITE_INFERIOR) == len(LIMITE_SUPERIOR) == 14
    assert LIMITE_INFERIOR.tolist() == [0] * 6 + [-20] * 3 + [-3] * 5
    assert LIMITE_SUPERIOR.tolist() == [100] * 3 + [50] * 3 + [20] * 3 + [3] * 5
    assert np.all((VETOR_PADRAO >= LIMITE_INFERIOR) & (VETOR_PADRAO <= LIMITE_SUPERIOR))


def test_repair_do_pymoo_deixa_toda_a_populacao_valida():
    X = np.random.default_rng(0).uniform(LIMITE_INFERIOR, LIMITE_SUPERIOR, size=(20, 14))
    reparados = RepairFuzzy()._do(None, X)
    assert reparados.shape == X.shape
    for original, reparado in zip(X, reparados):
        assert validar(reparado)
        np.testing.assert_array_equal(reparado, repair(original))


def test_problema_devolve_os_objetivos_de_avaliar():
    problema = AutoscalerProblem(CONFIG_CURTA)
    assert (problema.n_var, problema.n_obj) == (14, 2)
    F = problema.evaluate(VETOR_PADRAO.reshape(1, -1))
    metricas = avaliar(controlador_padrao(), config=CONFIG_CURTA)
    np.testing.assert_allclose(F[0], [metricas["slo_violations"], metricas["cost"]])


# indivíduo real gerado pelo NSGA-II: o conjunto de saída "adicionar"
# (1.1187 a 1.1318) cabe entre dois pontos da grade e some
VETOR_DEGENERADO = np.array(
    [13.9835, 40.4211, 71.3604, 2.3383, 3.1269, 46.1744, 4.6162, 13.6272, 18.5701,
     -1.3618, 0.1512, 1.1187, 1.1219, 1.1318]
)
# nesta entrada só dispara a regra que leva a "adicionar"
OBSERVACAO_SEM_SAIDA = {"cpu": 100.0, "fila": 78.0, "tendencia": 0.476}


def test_controlador_degenerado_levanta_o_erro_do_skfuzzy():
    with pytest.raises(EmptyMembershipError):
        params_to_controller(VETOR_DEGENERADO).decidir(OBSERVACAO_SEM_SAIDA)


def test_controlador_que_nao_defuzzifica_recebe_penalidade():
    # carga alta e constante: a fila cresce e leva à entrada sem saída
    config = ConfigAmbiente(serie_chegadas=np.full(20, 90.0))
    F = AutoscalerProblem(config).evaluate(VETOR_DEGENERADO.reshape(1, -1))
    np.testing.assert_allclose(F[0], [1.0, 10 * 20])


def _rodar_curto(tmp_path, seed=1, n_processos=1):
    return rodar_nsga2(
        "nasa", seed=seed, pop_size=8, n_gen=3, n_processos=n_processos, dir_saida=tmp_path, config=CONFIG_CURTA
    )


def test_rodar_nsga2_devolve_frente_valida_nao_dominada_e_salva(tmp_path):
    resultado = _rodar_curto(tmp_path)

    assert list(resultado.frente.columns) == NOMES_VARIAVEIS + NOMES_OBJETIVOS
    assert resultado.n_avaliacoes == 24
    for vetor in resultado.frente[NOMES_VARIAVEIS].to_numpy():
        assert validar(vetor)
    F = resultado.frente[NOMES_OBJETIVOS].to_numpy()
    for a in F:
        assert not any(np.all(b <= a) and np.any(b < a) for b in F)

    salvo = pd.read_csv(resultado.caminho_csv)
    pd.testing.assert_frame_equal(salvo, resultado.frente)
    metadados = json.loads(resultado.caminho_csv.with_suffix(".json").read_text(encoding="utf-8"))
    assert metadados["seed"] == 1 and metadados["n_avaliacoes"] == 24


def test_rodar_nsga2_e_reproduzivel_e_igual_em_paralelo(tmp_path):
    serial = _rodar_curto(tmp_path / "a")
    repetido = _rodar_curto(tmp_path / "b")
    paralelo = _rodar_curto(tmp_path / "c", n_processos=2)
    pd.testing.assert_frame_equal(serial.frente, repetido.frente)
    pd.testing.assert_frame_equal(serial.frente, paralelo.frente)


def _frente(pontos):
    frente = pd.DataFrame([VETOR_PADRAO] * len(pontos), columns=NOMES_VARIAVEIS)
    frente[NOMES_OBJETIVOS] = pontos
    return frente


def test_extrair_solucoes_tres_criterios():
    #                     slo,  custo
    frente = _frente([[0.50, 100], [0.12, 120], [0.00, 200]])
    solucoes = extrair_solucoes(frente)
    assert set(solucoes) == {"melhor_custo", "melhor_slo", "melhor_combinada"}
    assert solucoes["melhor_custo"]["cost"] == 100
    assert solucoes["melhor_slo"]["cost"] == 200
    assert solucoes["melhor_combinada"]["cost"] == 120


def test_criterio_do_artigo_pode_diferir_do_ponto_ideal():
    frente = _frente([[0.50, 100], [0.12, 120], [0.00, 200]])
    # baseline com custo alto e SLO baixo: em RPD, zerar a violação vale -100%
    # e qualquer violação acima da baseline custa muito caro
    solucoes = extrair_solucoes(frente, baseline={"cost": 200.0, "slo_violations": 0.05})
    assert solucoes["combinada_rpd"]["cost"] == 200
    assert solucoes["melhor_combinada"]["cost"] == 120


def test_extrair_solucoes_com_um_unico_ponto_e_baseline_sem_violacao():
    solucoes = extrair_solucoes(_frente([[0.1, 150]]), baseline={"cost": 100.0, "slo_violations": 0.0})
    assert set(solucoes) == {"melhor_custo", "melhor_slo", "melhor_combinada"}
    assert all(s["cost"] == 150 for s in solucoes.values())


def test_extrair_solucoes_rejeita_frente_vazia():
    with pytest.raises(ValueError):
        extrair_solucoes(_frente([[0.1, 150]]).iloc[:0])


def test_rpd_negativo_e_melhoria():
    assert rpd(75, 100) == pytest.approx(-25)
    assert rpd(0.15, 0.10) == pytest.approx(50)
    assert np.isnan(rpd(1, 0))


def test_plotar_pareto_salva_figura(tmp_path):
    caminho = tmp_path / "pareto.png"
    figura = plotar_pareto(
        _frente([[0.5, 100], [0.0, 200]]), {"cost": 150.0, "slo_violations": 0.2}, "nasa", salvar_em=caminho
    )
    plt.close(figura)
    assert caminho.stat().st_size > 0
