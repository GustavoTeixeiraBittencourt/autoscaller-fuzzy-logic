"""NSGA-II (pymoo) sobre as funções de pertinência do controlador fuzzy.

Replica o método de Ullah et al. (IEEE SSCI 2016): dois objetivos a
minimizar, violação de SLO e custo. Ver docs/SPEC.md, seção 8, e as
divergências em docs/DECISOES.md.

Uso paralelo no Windows: quem chamar ``rodar_nsga2`` com mais de um
processo precisa estar dentro de ``if __name__ == "__main__":``.
"""

from __future__ import annotations

import json
import multiprocessing
import os
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Optional

import numpy as np
import pandas as pd
from pymoo.algorithms.moo.nsga2 import NSGA2
from pymoo.core.callback import Callback
from pymoo.core.problem import ElementwiseProblem
from pymoo.core.repair import Repair
from pymoo.operators.crossover.sbx import SBX
from pymoo.operators.mutation.pm import PM
from pymoo.operators.sampling.rnd import FloatRandomSampling
from pymoo.optimize import minimize
from pymoo.parallelization.starmap import StarmapParallelization
from skfuzzy.defuzzify.exceptions import EmptyMembershipError

from environment import ConfigAmbiente
from fuzzy_controller import (
    DOMINIO_CPU,
    DOMINIO_DELTA,
    DOMINIO_FILA,
    DOMINIO_TENDENCIA,
    N_PARAMS,
    params_to_controller,
    repair,
)
from simulation import avaliar, resolver_passos
from workloads import TITULOS_TRACES, config_para_trace

DIR_OUTPUTS = Path(__file__).resolve().parent.parent / "outputs"

# mesma ordem do vetor de params_to_controller
NOMES_VARIAVEIS = (
    ["cpu_p1", "cpu_p2", "cpu_p3"]
    + ["fila_p1", "fila_p2", "fila_p3"]
    + ["tend_p1", "tend_p2", "tend_p3"]
    + ["saida_c1", "saida_c2", "saida_c3", "saida_c4", "saida_c5"]
)
NOMES_OBJETIVOS = ["slo_violations", "cost"]

_GRUPOS = [(DOMINIO_CPU, 3), (DOMINIO_FILA, 3), (DOMINIO_TENDENCIA, 3), (DOMINIO_DELTA, 5)]
LIMITE_INFERIOR = np.array([dominio[0] for dominio, n in _GRUPOS for _ in range(n)])
LIMITE_SUPERIOR = np.array([dominio[1] for dominio, n in _GRUPOS for _ in range(n)])

# parâmetros do NSGA-II (ver DECISOES.md: escolha e tempo medido)
TAMANHO_POPULACAO = 40
NUM_GERACOES = 30
PROB_CROSSOVER = 0.9
ETA_CROSSOVER = 15
ETA_MUTACAO = 20  # probabilidade de mutação: padrão do pymoo (1 / nº de variáveis)
MAX_PROCESSOS = 16  # núcleos físicos da máquina usada nas medições


class RepairFuzzy(Repair):
    """Aplica ``fuzzy_controller.repair`` a toda a população gerada
    (amostragem inicial, crossover e mutação), antes da avaliação."""

    def _do(self, problem, X, **kwargs):
        return np.array([repair(x) for x in X])


class AutoscalerProblem(ElementwiseProblem):
    """14 variáveis reais -> (slo_violations, cost) via ``avaliar``."""

    def __init__(self, config: ConfigAmbiente, seed_ambiente: int = 0, **kwargs):
        super().__init__(n_var=N_PARAMS, n_obj=2, xl=LIMITE_INFERIOR, xu=LIMITE_SUPERIOR, **kwargs)
        self.config = config
        self.seed_ambiente = seed_ambiente

    @property
    def penalidade(self) -> np.ndarray:
        """Pior valor possível nos dois objetivos."""
        return np.array([1.0, float(self.config.n_max * resolver_passos(self.config, None))])

    def _evaluate(self, x, out, *args, **kwargs):
        try:
            metricas = avaliar(params_to_controller(x), config=self.config, seed=self.seed_ambiente)
        except EmptyMembershipError:
            # conjunto de saída estreito demais para a grade de 201 pontos:
            # o controlador não consegue defuzzificar, logo é inutilizável
            out["F"] = self.penalidade
            return
        out["F"] = np.array([metricas[nome] for nome in NOMES_OBJETIVOS])


class _ContadorPenalidades(Callback):
    def __init__(self):
        super().__init__()
        self.total = 0

    def notify(self, algorithm):
        avaliados = algorithm.pop if algorithm.off is None else algorithm.off
        self.total += int(np.all(avaliados.get("F") == algorithm.problem.penalidade, axis=1).sum())


@dataclass
class ResultadoNSGA2:
    trace: str
    seed: int
    frente: pd.DataFrame  # colunas NOMES_VARIAVEIS + NOMES_OBJETIVOS, ordenada por custo
    tempo_s: float
    n_avaliacoes: int
    n_penalizados: int
    parametros: dict
    caminho_csv: Optional[Path] = None


def _montar_frente(X, F) -> pd.DataFrame:
    frente = pd.DataFrame(np.atleast_2d(X), columns=NOMES_VARIAVEIS)
    frente[NOMES_OBJETIVOS] = np.atleast_2d(F)
    return frente.sort_values(["cost", "slo_violations"], ignore_index=True)


def rodar_nsga2(
    trace: str,
    seed: int,
    pop_size: int = TAMANHO_POPULACAO,
    n_gen: int = NUM_GERACOES,
    n_processos: Optional[int] = None,
    dir_saida=DIR_OUTPUTS,
    config: Optional[ConfigAmbiente] = None,
    verbose: bool = False,
) -> ResultadoNSGA2:
    """Roda o NSGA-II num trace ("nasa"/"wc98") e salva a frente de Pareto
    em ``dir_saida``. ``config`` sobrepõe a configuração do trace (usado
    nos testes). O resultado não depende de ``n_processos``."""
    config = config or config_para_trace(trace)
    if n_processos is None:
        n_processos = min(MAX_PROCESSOS, os.cpu_count() or 1)

    algoritmo = NSGA2(
        pop_size=pop_size,
        sampling=FloatRandomSampling(),
        crossover=SBX(prob=PROB_CROSSOVER, eta=ETA_CROSSOVER),
        mutation=PM(eta=ETA_MUTACAO),
        repair=RepairFuzzy(),
        eliminate_duplicates=True,
    )
    contador = _ContadorPenalidades()

    def executar(**kwargs_problema):
        problema = AutoscalerProblem(config, **kwargs_problema)
        return minimize(problema, algoritmo, ("n_gen", n_gen), seed=seed, callback=contador, verbose=verbose)

    inicio = time.perf_counter()
    if n_processos > 1:
        with multiprocessing.Pool(n_processos) as pool:
            resultado = executar(elementwise_runner=StarmapParallelization(pool.starmap))
    else:
        resultado = executar()
    tempo_s = time.perf_counter() - inicio

    parametros = {
        "pop_size": pop_size,
        "n_gen": n_gen,
        "crossover": f"SBX(prob={PROB_CROSSOVER}, eta={ETA_CROSSOVER})",
        "mutacao": f"PM(eta={ETA_MUTACAO}, prob=1/{N_PARAMS})",
        "n_processos": n_processos,
    }
    saida = ResultadoNSGA2(
        trace=trace,
        seed=seed,
        frente=_montar_frente(resultado.X, resultado.F),
        tempo_s=tempo_s,
        n_avaliacoes=int(resultado.algorithm.evaluator.n_eval),
        n_penalizados=contador.total,
        parametros=parametros,
    )

    dir_saida = Path(dir_saida)
    dir_saida.mkdir(parents=True, exist_ok=True)
    base = dir_saida / f"pareto_{trace}_seed{seed}"
    saida.caminho_csv = base.with_suffix(".csv")
    saida.frente.to_csv(saida.caminho_csv, index=False, lineterminator="\n")
    metadados = {
        "trace": trace,
        "seed": seed,
        "tempo_s": round(tempo_s, 1),
        "n_avaliacoes": saida.n_avaliacoes,
        "n_penalizados": saida.n_penalizados,
        **parametros,
    }
    base.with_suffix(".json").write_text(json.dumps(metadados, indent=2), encoding="utf-8")
    return saida


def rpd(valor_otimizado: float, valor_baseline: float) -> float:
    """Desvio percentual relativo (equações 4 e 5 do artigo):
    (otimizado - baseline) / baseline * 100. Negativo = melhoria. Com
    baseline zero o RPD não é definido: devolve NaN."""
    if valor_baseline == 0:
        return float("nan")
    return (valor_otimizado - valor_baseline) / valor_baseline * 100.0


def extrair_solucoes(frente: pd.DataFrame, baseline: Optional[dict] = None) -> dict[str, pd.Series]:
    """As soluções da Tabela III do artigo, tiradas de uma frente de Pareto.

    - ``melhor_custo``: menor custo (empate: menor violação);
    - ``melhor_slo``: menor violação (empate: menor custo);
    - ``melhor_combinada``: mais próxima do ponto ideal, com os objetivos
      normalizados para [0, 1] pelos extremos da própria frente;
    - ``combinada_rpd`` (só com ``baseline``): o critério descrito na seção
      V-B do artigo, menor RPD_custo + RPD_slo.
    """
    if frente.empty:
        raise ValueError("frente de Pareto vazia")
    frente = frente.reset_index(drop=True)
    objetivos = frente[NOMES_OBJETIVOS].to_numpy(dtype=float)
    ideal = objetivos.min(axis=0)
    amplitude = objetivos.max(axis=0) - ideal
    amplitude[amplitude == 0] = 1.0  # objetivo constante: não pesa na distância
    distancias = np.linalg.norm((objetivos - ideal) / amplitude, axis=1)

    solucoes = {
        "melhor_custo": frente.loc[frente.sort_values(["cost", "slo_violations"]).index[0]],
        "melhor_slo": frente.loc[frente.sort_values(["slo_violations", "cost"]).index[0]],
        "melhor_combinada": frente.loc[int(np.argmin(distancias))],
    }
    if baseline is not None and all(baseline[nome] != 0 for nome in NOMES_OBJETIVOS):
        soma = sum((frente[nome] - baseline[nome]) / baseline[nome] * 100.0 for nome in NOMES_OBJETIVOS)
        solucoes["combinada_rpd"] = frente.loc[soma.idxmin()]
    return solucoes


def plotar_pareto(frente: pd.DataFrame, baseline: dict, trace: str, salvar_em=None, titulo: Optional[str] = None):
    """Frente de Pareto (eixos como na Fig. 5 do artigo: custo x violação
    de SLO) com o fuzzy manual marcado como ponto de referência."""
    import matplotlib.pyplot as plt

    fig, ax = plt.subplots(figsize=(7, 4.5))
    ax.scatter(
        frente["cost"], frente["slo_violations"] * 100, s=45, color="#2a78d6",
        edgecolors="white", linewidths=0.8, label="frente de Pareto (NSGA-II)", zorder=3,
    )
    ax.scatter(
        [baseline["cost"]], [baseline["slo_violations"] * 100], marker="*", s=240, color="#eb6834",
        edgecolors="white", linewidths=0.8, label="fuzzy manual (baseline)", zorder=4,
    )
    ax.annotate(
        f"baseline ({baseline['cost']:.0f}; {baseline['slo_violations'] * 100:.2f}%)",
        (baseline["cost"], baseline["slo_violations"] * 100),
        textcoords="offset points", xytext=(8, 8), fontsize=9, color="#333333",
    )
    ax.set_xlabel("custo (soma de instâncias × passo)")
    ax.set_ylabel("violação de SLO (% dos passos)")
    ax.set_title(titulo or f"{TITULOS_TRACES.get(trace, trace)}: frente de Pareto")
    ax.grid(True, color="#e5e5e5", linewidth=0.8)
    ax.set_axisbelow(True)
    ax.spines[["top", "right"]].set_visible(False)
    ax.margins(0.1)
    ax.legend(frameon=False)
    fig.tight_layout()
    if salvar_em:
        fig.savefig(salvar_em, dpi=150)
    return fig
