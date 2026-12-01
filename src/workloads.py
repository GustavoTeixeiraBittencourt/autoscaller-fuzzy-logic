"""Workloads reais (NASA-HTTP e WorldCup98) para o ambiente simulado.

Pipeline (ver docs/SPEC.md, seção 8, e docs/DECISOES.md):

    log bruto -> requisições por minuto -> janela de 4 h com o maior pico
    -> escala para a capacidade do simulador -> data/<nome>_4h.csv

Os traces brutos vêm de ``scripts/baixar_traces.py`` (data/raw/); a
preparação completa é feita por ``scripts/preparar_workloads.py``.
"""

from __future__ import annotations

import gzip
import re
from collections import Counter
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

from environment import ConfigAmbiente

DIR_DATA = Path(__file__).resolve().parent.parent / "data"
DIR_RAW = DIR_DATA / "raw"

ARQUIVO_NASA = "NASA_access_log_Jul95.gz"
# dia 78 = 12/07/1998, final da Copa; a 2ª parte do dia cobre o fim da tarde
# e o jogo (ver DECISOES.md sobre a escolha)
ARQUIVO_WC98 = "wc_day78_2.gz"

NOMES_TRACES = ("nasa", "wc98")
TITULOS_TRACES = {"nasa": "Nasa", "wc98": "Worldcup"}

JANELA_HORAS = 4
# carga máxima atendível = n_max * capacidade = 100 req/passo
PICO_ALVO = 90.0
# espera máxima tolerada nos traces, em passos (= minutos); o modo sintético
# continua com o padrão do ConfigAmbiente (ver DECISOES.md)
LIMITE_SLO_TRACES = 1.0

# registro binário do WorldCup98: 20 bytes, big-endian
DTYPE_WC98 = np.dtype(
    [
        ("timestamp", ">u4"),
        ("clientID", ">u4"),
        ("objectID", ">u4"),
        ("size", ">u4"),
        ("method", "u1"),
        ("status", "u1"),
        ("type", "u1"),
        ("server", "u1"),
    ]
)
# o timestamp é GMT; o horário local da Copa (Paris) era GMT+2
FUSO_WC98_SEGUNDOS = 2 * 3600

_LINHA_NASA = re.compile(
    r"^\S+ \S+ \S+ "
    r"\[(\d{2}/[A-Z][a-z]{2}/\d{4}:\d{2}:\d{2}):(\d{2}) [+-]\d{4}\] "
    r'".*" \d{3} (?:\d+|-)\s*$'
)
_MESES = {m: i for i, m in enumerate("Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), start=1)}


def _abrir(caminho, modo: str, **kwargs):
    caminho = Path(caminho)
    abrir = gzip.open if caminho.suffix == ".gz" else open
    return abrir(caminho, modo, **kwargs)


def _minuto_nasa(chave: str) -> datetime:
    """'01/Jul/1995:00:00' -> datetime (horário local do servidor)."""
    data, hora, minuto = chave.split(":")
    dia, mes, ano = data.split("/")
    return datetime(int(ano), _MESES[mes], int(dia), int(hora), int(minuto))


def _serie_por_minuto(contagens: pd.Series) -> pd.Series:
    """Completa com zero os minutos sem requisição."""
    indice = pd.date_range(contagens.index.min(), contagens.index.max(), freq="min")
    serie = contagens.reindex(indice, fill_value=0).astype(int)
    serie.index.name = "minuto"
    serie.name = "requisicoes"
    return serie


def carregar_nasa(caminho) -> pd.Series:
    """Requisições por minuto do log ASCII da NASA (.gz ou texto puro).

    Linhas malformadas são descartadas; a quantidade fica em
    ``serie.attrs["linhas_descartadas"]``.
    """
    por_chave: Counter = Counter()
    descartadas = 0
    with _abrir(caminho, "rt", encoding="latin-1", errors="replace") as arquivo:
        for linha in arquivo:
            achado = _LINHA_NASA.match(linha)
            if achado is None or int(achado.group(2)) > 59:
                descartadas += 1
                continue
            por_chave[achado.group(1)] += 1

    por_minuto = {}
    for chave, total in por_chave.items():
        try:
            por_minuto[_minuto_nasa(chave)] = total
        except (ValueError, KeyError):  # data impossível, p.ex. hora 27
            descartadas += total
    if not por_minuto:
        raise ValueError(f"nenhuma linha válida em {caminho}")

    serie = _serie_por_minuto(pd.Series(por_minuto).sort_index())
    serie.attrs["linhas_descartadas"] = descartadas
    return serie


def carregar_wc98(caminho) -> pd.Series:
    """Requisições por minuto de um arquivo binário do WorldCup98, no
    horário local de Paris. Lê direto com numpy (sem as ferramentas em C)."""
    with _abrir(caminho, "rb") as arquivo:
        bruto = arquivo.read()
    if not bruto:
        raise ValueError(f"arquivo vazio: {caminho}")
    if len(bruto) % DTYPE_WC98.itemsize != 0:
        raise ValueError(
            f"{caminho}: {len(bruto)} bytes não é múltiplo de {DTYPE_WC98.itemsize} (arquivo truncado?)"
        )
    registros = np.frombuffer(bruto, dtype=DTYPE_WC98)
    minutos = (registros["timestamp"].astype(np.int64) + FUSO_WC98_SEGUNDOS) // 60
    valores, totais = np.unique(minutos, return_counts=True)
    contagens = pd.Series(totais, index=pd.to_datetime(valores * 60, unit="s"))
    return _serie_por_minuto(contagens)


def recortar_janela(serie: pd.Series, horas: float = JANELA_HORAS) -> pd.Series:
    """Janela de ``horas`` centrada no maior pico (o minuto de maior valor).

    Perto das bordas a janela é deslocada para continuar com o tamanho
    pedido. Se a série for menor que a janela, levanta ValueError.
    """
    tamanho = int(round(horas * 60))
    if len(serie) < tamanho:
        raise ValueError(f"série com {len(serie)} minutos é menor que a janela de {tamanho}")
    indice_pico = int(np.argmax(serie.to_numpy()))
    inicio = int(np.clip(indice_pico - tamanho // 2, 0, len(serie) - tamanho))
    return serie.iloc[inicio : inicio + tamanho].copy()


def escalar(serie: pd.Series, pico_alvo: float = PICO_ALVO) -> pd.Series:
    """Escala linear para que o máximo da série seja ``pico_alvo``
    (req/passo). O fator usado fica em ``resultado.attrs["fator"]``."""
    maximo = float(serie.max())
    if maximo <= 0:
        raise ValueError("série sem requisições: não há como escalar")
    fator = pico_alvo / maximo
    escalada = serie.astype(float) * fator
    escalada.attrs["fator"] = fator
    return escalada


def salvar_csv(janela: pd.Series, escalada: pd.Series, caminho) -> None:
    tabela = pd.DataFrame(
        {"minuto": janela.index, "requisicoes": janela.to_numpy(), "requisicoes_escaladas": escalada.to_numpy()}
    )
    tabela.to_csv(caminho, index=False, float_format="%.6f", lineterminator="\n")


def ler_csv(nome: str, diretorio=DIR_DATA) -> pd.DataFrame:
    if nome not in NOMES_TRACES:
        raise ValueError(f"trace desconhecido: {nome!r} (use um de {NOMES_TRACES})")
    return pd.read_csv(Path(diretorio) / f"{nome}_4h.csv", parse_dates=["minuto"])


def config_para_trace(nome: str, diretorio=DIR_DATA) -> ConfigAmbiente:
    """ConfigAmbiente pronto para "nasa" ou "wc98": chegadas = trace
    escalado, sem ruído, e limite de SLO de ``LIMITE_SLO_TRACES``; demais
    parâmetros iguais aos do modo sintético."""
    serie = ler_csv(nome, diretorio)["requisicoes_escaladas"].to_numpy(dtype=float)
    return ConfigAmbiente(serie_chegadas=serie, limite_slo=LIMITE_SLO_TRACES)
