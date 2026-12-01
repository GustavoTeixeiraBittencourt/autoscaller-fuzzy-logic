"""Experimentos: NSGA-II em cada trace com 5 seeds, comparado ao fuzzy manual.

Uso (a partir da raiz do projeto):
    python scripts/rodar_experimentos.py                      # completo
    python scripts/rodar_experimentos.py --apenas-baseline    # só a "Tabela II"
    python scripts/rodar_experimentos.py --traces nasa --seeds 1 \
        --saida outputs/piloto --figuras docs                 # piloto

Saídas (CSV e Markdown) em --saida:
    tabela2_baseline           fuzzy manual por trace (Tabela II do artigo)
    tabela3_execucoes          soluções extraídas de cada execução, com RPD
    tabela3_resumo             média ± desvio, melhor e pior entre as seeds
e, por execução, pareto_<trace>_seed<k>.csv/.json/.png.
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from fuzzy_controller import controlador_padrao
from otimizacao import (
    DIR_OUTPUTS,
    NUM_GERACOES,
    TAMANHO_POPULACAO,
    extrair_solucoes,
    plotar_pareto,
    rodar_nsga2,
    rpd,
)
from simulation import avaliar
from workloads import NOMES_TRACES, TITULOS_TRACES, config_para_trace

SEEDS = [1, 2, 3, 4, 5]

ROTULOS_SOLUCOES = {
    "melhor_custo": "Melhor em custo",
    "melhor_slo": "Melhor em SLO",
    "melhor_combinada": "Combinada (ponto ideal)",
    "combinada_rpd": "Combinada (menor soma de RPD, critério do artigo)",
}
COLUNAS_METRICAS = {
    "custo": "Custo",
    "rpd_custo": "RPD custo (%)",
    "slo_pct": "SLO (% passos)",
    "rpd_slo": "RPD SLO (%)",
    "rpd_soma": "RPD custo+SLO",
}


def medir_baseline(trace: str) -> dict:
    return avaliar(controlador_padrao(), config=config_para_trace(trace))


def linhas_da_execucao(trace: str, seed: int, frente: pd.DataFrame, baseline: dict) -> list[dict]:
    linhas = []
    for chave, solucao in extrair_solucoes(frente, baseline=baseline).items():
        rpd_custo = rpd(solucao["cost"], baseline["cost"])
        rpd_slo = rpd(solucao["slo_violations"], baseline["slo_violations"])
        linhas.append(
            {
                "trace": trace,
                "seed": seed,
                "solucao": chave,
                "custo": float(solucao["cost"]),
                "rpd_custo": rpd_custo,
                "slo_pct": float(solucao["slo_violations"]) * 100,
                "rpd_slo": rpd_slo,
                "rpd_soma": rpd_custo + rpd_slo,
            }
        )
    return linhas


def resumir(execucoes: pd.DataFrame) -> pd.DataFrame:
    """Média, desvio padrão (amostral), melhor e pior por trace x solução.
    Em todas as métricas, menor é melhor."""
    linhas = []
    for (trace, solucao), grupo in execucoes.groupby(["trace", "solucao"], sort=False):
        for metrica in COLUNAS_METRICAS:
            valores = grupo[metrica]
            linhas.append(
                {
                    "trace": trace,
                    "solucao": solucao,
                    "metrica": metrica,
                    "n": int(valores.count()),
                    "media": valores.mean(),
                    "desvio": valores.std(ddof=1),
                    "melhor": valores.min(),
                    "pior": valores.max(),
                }
            )
    return pd.DataFrame(linhas)


def _num(valor: float) -> str:
    return "—" if pd.isna(valor) else f"{valor:.2f}"


def markdown(cabecalho: list[str], linhas: list[list[str]]) -> str:
    tabela = [cabecalho, ["---"] * len(cabecalho)] + linhas
    return "\n".join("| " + " | ".join(linha) + " |" for linha in tabela) + "\n"


def markdown_baseline(baselines: dict[str, dict]) -> str:
    linhas = [
        [TITULOS_TRACES[t], f"{b['cost']:.0f}", f"{b['slo_violations'] * 100:.2f}",
         f"{b['fila_maxima']:.1f}", str(b["num_mudancas_escala"])]
        for t, b in baselines.items()
    ]
    cabecalho = ["Workload", "Custo", "SLO (% passos)", "Fila máxima", "Mudanças de escala"]
    return "## Fuzzy manual (equivalente à Tabela II do artigo)\n\n" + markdown(cabecalho, linhas)


def markdown_resumo(resumo: pd.DataFrame) -> str:
    """Formato da Tabela III (uma linha por workload x solução), com
    média ± desvio e, em tabelas separadas, melhor e pior execução."""
    secoes = []
    for titulo, formatar in [
        ("Média ± desvio padrão", lambda r: f"{_num(r['media'])} ± {_num(r['desvio'])}"),
        ("Melhor execução (por métrica)", lambda r: _num(r["melhor"])),
        ("Pior execução (por métrica)", lambda r: _num(r["pior"])),
    ]:
        linhas = []
        for (trace, solucao), grupo in resumo.groupby(["trace", "solucao"], sort=False):
            por_metrica = grupo.set_index("metrica")
            linhas.append(
                [TITULOS_TRACES[trace], ROTULOS_SOLUCOES[solucao], str(int(por_metrica["n"].max()))]
                + [formatar(por_metrica.loc[m]) for m in COLUNAS_METRICAS]
            )
        cabecalho = ["Workload", "Solução", "n"] + list(COLUNAS_METRICAS.values())
        secoes.append(f"## {titulo}\n\n" + markdown(cabecalho, linhas))
    nota = (
        "RPD = (NSGA-II − manual) / manual × 100; negativo = melhoria. Em cada métrica, "
        "melhor = mínimo e pior = máximo entre as seeds (podem vir de execuções diferentes).\n"
    )
    return "\n".join(secoes) + "\n" + nota


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--traces", nargs="+", default=list(NOMES_TRACES), choices=NOMES_TRACES)
    parser.add_argument("--seeds", nargs="+", type=int, default=SEEDS)
    parser.add_argument("--pop", type=int, default=TAMANHO_POPULACAO)
    parser.add_argument("--geracoes", type=int, default=NUM_GERACOES)
    parser.add_argument("--processos", type=int, default=None)
    parser.add_argument("--saida", type=Path, default=DIR_OUTPUTS)
    parser.add_argument("--figuras", type=Path, default=None, help="pasta das figuras (padrão: --saida)")
    parser.add_argument("--apenas-baseline", action="store_true")
    args = parser.parse_args()
    args.saida.mkdir(parents=True, exist_ok=True)
    dir_figuras = args.figuras or args.saida
    dir_figuras.mkdir(parents=True, exist_ok=True)

    baselines = {trace: medir_baseline(trace) for trace in args.traces}
    pd.DataFrame.from_dict(baselines, orient="index").to_csv(
        args.saida / "tabela2_baseline.csv", index_label="trace", lineterminator="\n"
    )
    texto = markdown_baseline(baselines)
    (args.saida / "tabela2_baseline.md").write_text(texto, encoding="utf-8")
    print(texto)
    if args.apenas_baseline:
        return

    linhas = []
    for trace in args.traces:
        for seed in args.seeds:
            print(f"NSGA-II: trace={trace} seed={seed} pop={args.pop} gerações={args.geracoes}", flush=True)
            resultado = rodar_nsga2(
                trace, seed, pop_size=args.pop, n_gen=args.geracoes,
                n_processos=args.processos, dir_saida=args.saida,
            )
            print(
                f"  {resultado.tempo_s:.0f} s, {resultado.n_avaliacoes} avaliações, "
                f"{resultado.n_penalizados} penalizadas, {len(resultado.frente)} soluções na frente",
                flush=True,
            )
            figura = plotar_pareto(
                resultado.frente, baselines[trace], trace,
                salvar_em=dir_figuras / f"pareto_{trace}_seed{seed}.png",
                titulo=f"{TITULOS_TRACES[trace]}: frente de Pareto (seed {seed})",
            )
            plt.close(figura)
            linhas += linhas_da_execucao(trace, seed, resultado.frente, baselines[trace])

            # grava a cada execução: uma interrupção não perde o que já rodou
            execucoes = pd.DataFrame(linhas)
            resumo = resumir(execucoes)
            execucoes.to_csv(args.saida / "tabela3_execucoes.csv", index=False, lineterminator="\n")
            resumo.to_csv(args.saida / "tabela3_resumo.csv", index=False, lineterminator="\n")
            (args.saida / "tabela3_resumo.md").write_text(
                markdown_baseline(baselines) + "\n" + markdown_resumo(resumo), encoding="utf-8"
            )

    print(markdown_resumo(resumir(pd.DataFrame(linhas))))


if __name__ == "__main__":
    main()
