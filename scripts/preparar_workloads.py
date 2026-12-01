"""Gera data/nasa_4h.csv, data/wc98_4h.csv e docs/fig4_workloads.png.

Uso (a partir da raiz do projeto, depois de scripts/baixar_traces.py):
    python scripts/preparar_workloads.py
"""
from __future__ import annotations

import sys
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "src"))

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np

from workloads import (
    ARQUIVO_NASA,
    ARQUIVO_WC98,
    DIR_DATA,
    DIR_RAW,
    TITULOS_TRACES,
    carregar_nasa,
    carregar_wc98,
    escalar,
    ler_csv,
    recortar_janela,
    salvar_csv,
)

CAMINHO_FIGURA = RAIZ / "docs" / "fig4_workloads.png"
ORDEM_FIGURA = ("wc98", "nasa")  # mesma ordem da Fig. 4 do artigo


def carregar(nome: str):
    if nome == "nasa":
        return carregar_nasa(DIR_RAW / ARQUIVO_NASA)
    # um arquivo é um pedaço do dia: o primeiro e o último minuto podem
    # estar incompletos
    return carregar_wc98(DIR_RAW / ARQUIVO_WC98).iloc[1:-1]


def preparar(nome: str) -> None:
    serie = carregar(nome)
    janela = recortar_janela(serie)
    escalada = escalar(janela)
    salvar_csv(janela, escalada, DIR_DATA / f"{nome}_4h.csv")

    print(f"== {nome} ==")
    print(f"arquivo: {serie.index[0]} a {serie.index[-1]} ({len(serie)} min, {serie.sum()} requisições)")
    if nome == "nasa":
        print(f"linhas malformadas descartadas: {serie.attrs['linhas_descartadas']}")
    print(f"janela: {janela.index[0]} a {janela.index[-1]}; pico no minuto {int(np.argmax(janela.to_numpy()))}")
    print(f"original (req/min): mín={janela.min()} média={janela.mean():.1f} máx={janela.max()}")
    print(f"fator de escala: {escalada.attrs['fator']:.8f}")
    print(f"escalada (req/passo): mín={escalada.min():.2f} média={escalada.mean():.2f} máx={escalada.max():.2f}")


def plotar_figura() -> None:
    fig, eixos = plt.subplots(1, 2, figsize=(10, 3.6))
    for ax, nome in zip(eixos, ORDEM_FIGURA):
        tabela = ler_csv(nome)
        horas = np.arange(len(tabela)) / 60
        ax.plot(horas, tabela["requisicoes"] / 1000, color="#e34948", linewidth=1.2)
        ax.set_title(TITULOS_TRACES[nome])
        ax.set_xlabel("Time (Hours)")
        ax.set_ylabel("Reqs Per Min (1 * 1000)")
        ax.set_xticks(range(5), [f"{h:02d}" for h in range(5)])
        ax.set_xlim(0, 4)
        ax.set_ylim(bottom=0)
        ax.grid(True, color="#e5e5e5", linewidth=0.8)
        ax.set_axisbelow(True)
        ax.spines[["top", "right"]].set_visible(False)
    fig.tight_layout()
    fig.savefig(CAMINHO_FIGURA, dpi=150)
    plt.close(fig)
    print(f"figura salva em {CAMINHO_FIGURA}")


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    for nome in ("nasa", "wc98"):
        preparar(nome)
    plotar_figura()


if __name__ == "__main__":
    main()
