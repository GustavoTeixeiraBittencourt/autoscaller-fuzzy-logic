"""Gráfico consolidado, no espírito da Fig. 5 do artigo: um painel por
workload com as frentes de Pareto de todas as seeds e o fuzzy manual.

Uso (a partir da raiz do projeto, depois dos experimentos):
    python scripts/plotar_consolidado.py --entrada outputs/final \
        --saida docs/resultados/pareto_consolidado.png

Espera em --entrada uma pasta por trace (<entrada>/<trace>/) com os
arquivos gerados por rodar_experimentos.py.
"""
from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import pandas as pd

from workloads import TITULOS_TRACES

ORDEM_PAINEIS = ("wc98", "nasa")  # mesma ordem das figuras do artigo
# cor e marcador por seed: a identificação não depende só da cor
ESTILOS = [("#2a78d6", "o"), ("#1baf7a", "s"), ("#eda100", "^"), ("#008300", "D"), ("#4a3aa7", "v")]


def carregar_trace(pasta: Path, trace: str) -> tuple[dict[int, pd.DataFrame], pd.Series]:
    """Frentes por seed e baseline de um trace."""
    frentes = {}
    for caminho in pasta.glob(f"pareto_{trace}_seed*.csv"):
        seed = int(re.search(r"seed(\d+)", caminho.stem).group(1))
        frentes[seed] = pd.read_csv(caminho)
    if not frentes:
        raise FileNotFoundError(f"nenhuma frente de {trace} em {pasta}")
    baseline = pd.read_csv(pasta / "tabela2_baseline.csv", index_col="trace").loc[trace]
    return dict(sorted(frentes.items())), baseline


def plotar(entrada: Path, saida: Path):
    fig, eixos = plt.subplots(1, 2, figsize=(11, 4.6), sharey=True)
    for ax, trace in zip(eixos, ORDEM_PAINEIS):
        frentes, baseline = carregar_trace(entrada / trace, trace)
        for i, (seed, frente) in enumerate(frentes.items()):
            cor, marcador = ESTILOS[i % len(ESTILOS)]
            ax.scatter(
                frente["cost"], frente["slo_violations"] * 100, s=26, color=cor, marker=marcador,
                edgecolors="white", linewidths=0.5, alpha=0.85, label=f"seed {seed}", zorder=3,
            )
        ax.scatter(
            [baseline["cost"]], [baseline["slo_violations"] * 100], marker="*", s=280, color="#e34948",
            edgecolors="black", linewidths=0.7, label="fuzzy manual", zorder=4,
        )
        ax.set_title(f"{TITULOS_TRACES[trace]} (manual: {baseline['cost']:.0f}; "
                     f"{baseline['slo_violations'] * 100:.2f}%)", fontsize=11)
        ax.set_xlabel("custo (soma de instâncias × passo)")
        ax.grid(True, color="#e5e5e5", linewidth=0.8)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    eixos[0].set_ylabel("violação de SLO (% dos passos)")
    rotulos = eixos[1].get_legend_handles_labels()
    fig.legend(*rotulos, loc="lower center", ncol=len(rotulos[1]), frameon=False)
    fig.tight_layout(rect=(0, 0.07, 1, 1))
    saida.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(saida, dpi=150)
    return fig


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--entrada", type=Path, default=RAIZ / "outputs" / "final")
    parser.add_argument("--saida", type=Path, default=RAIZ / "docs" / "resultados" / "pareto_consolidado.png")
    args = parser.parse_args()
    plt.close(plotar(args.entrada, args.saida))
    print(f"figura salva em {args.saida}")


if __name__ == "__main__":
    main()
