import sys
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from plotar_consolidado import carregar_trace, plotar


def _criar(pasta, trace, seeds):
    pasta.mkdir(parents=True)
    for seed in seeds:
        pd.DataFrame({"cost": [100, 200], "slo_violations": [0.5, 0.0]}).to_csv(
            pasta / f"pareto_{trace}_seed{seed}.csv", index=False
        )
    pd.DataFrame({"trace": [trace], "cost": [150.0], "slo_violations": [0.2]}).to_csv(
        pasta / "tabela2_baseline.csv", index=False
    )


def test_figura_tem_um_painel_por_trace_com_todas_as_seeds_e_a_baseline(tmp_path):
    for trace in ("nasa", "wc98"):
        _criar(tmp_path / trace, trace, [2, 1])

    figura = plotar(tmp_path, tmp_path / "saida" / "figura.png")

    assert len(figura.axes) == 2
    for ax in figura.axes:
        assert ax.get_legend_handles_labels()[1] == ["seed 1", "seed 2", "fuzzy manual"]
    assert (tmp_path / "saida" / "figura.png").stat().st_size > 0
    plt.close(figura)


def test_trace_sem_frentes_levanta_erro_claro(tmp_path):
    with pytest.raises(FileNotFoundError, match="nenhuma frente"):
        carregar_trace(tmp_path, "nasa")
