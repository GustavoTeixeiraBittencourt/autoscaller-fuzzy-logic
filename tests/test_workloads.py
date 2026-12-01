import gzip
import struct

import numpy as np
import pandas as pd
import pytest

from environment import ConfigAmbiente
from workloads import (
    DTYPE_WC98,
    PICO_ALVO,
    carregar_nasa,
    carregar_wc98,
    config_para_trace,
    escalar,
    ler_csv,
    recortar_janela,
    salvar_csv,
)


def _linha(quando, pedido="GET /index.html HTTP/1.0", fim="200 1839"):
    return f'host.exemplo.com - - [{quando} -0400] "{pedido}" {fim}\n'


def test_carregar_nasa_conta_por_minuto_preenche_buracos_e_descarta_malformadas(tmp_path):
    linhas = [
        _linha("01/Jul/1995:00:00:01"),
        _linha("01/Jul/1995:00:00:59", fim="304 -"),
        _linha("01/Jul/1995:00:00:30", pedido='GET /a"b HTTP/1.0'),  # aspas no pedido: válida
        _linha("01/Jul/1995:00:03:00"),
        "lixo qualquer\n",
        "\n",
        'host - - [01/Jul/1995:00:01:00 -0400] "GET /x HTTP/1.0" 200\n',  # sem bytes
        _linha("01/Xyz/1995:00:01:00"),  # mês inexistente
        _linha("32/Jul/1995:00:01:00"),  # dia inexistente
        "alyssa.p",  # linha truncada
    ]
    caminho = tmp_path / "log.gz"
    with gzip.open(caminho, "wt", encoding="latin-1") as arquivo:
        arquivo.writelines(linhas)

    serie = carregar_nasa(caminho)

    assert serie.tolist() == [3, 0, 0, 1]
    assert serie.index[0] == pd.Timestamp("1995-07-01 00:00")
    assert serie.attrs["linhas_descartadas"] == 6


def _registro(timestamp):
    return struct.pack(">IIIIBBBB", timestamp, 1, 2, 3, 0, 2, 1, 5)


def test_dtype_wc98_tem_20_bytes():
    assert DTYPE_WC98.itemsize == 20


def test_carregar_wc98_le_binario_big_endian_no_horario_de_paris(tmp_path):
    meio_dia_gmt = int(pd.Timestamp("1998-07-12 12:00:00").timestamp())
    instantes = [meio_dia_gmt, meio_dia_gmt + 59, meio_dia_gmt + 120]
    caminho = tmp_path / "wc.gz"
    with gzip.open(caminho, "wb") as arquivo:
        arquivo.write(b"".join(_registro(t) for t in instantes))

    serie = carregar_wc98(caminho)

    assert serie.tolist() == [2, 0, 1]
    assert serie.index[0] == pd.Timestamp("1998-07-12 14:00")


@pytest.mark.parametrize("conteudo", [b"", _registro(0) + b"\x00" * 7])
def test_carregar_wc98_rejeita_arquivo_vazio_ou_truncado(tmp_path, conteudo):
    caminho = tmp_path / "wc.bin"
    caminho.write_bytes(conteudo)
    with pytest.raises(ValueError):
        carregar_wc98(caminho)


def _serie(valores):
    return pd.Series(valores, index=pd.date_range("1995-07-13", periods=len(valores), freq="min"))


def test_recortar_janela_centraliza_no_maior_pico():
    valores = np.ones(1000)
    valores[200] = 50
    valores[600] = 80
    janela = recortar_janela(_serie(valores), horas=4)
    assert len(janela) == 240
    assert janela.max() == 80
    assert int(np.argmax(janela.to_numpy())) == 120


@pytest.mark.parametrize("posicao, esperado", [(3, 3), (997, 237)])
def test_recortar_janela_nas_bordas_mantem_o_tamanho(posicao, esperado):
    valores = np.ones(1000)
    valores[posicao] = 10
    janela = recortar_janela(_serie(valores), horas=4)
    assert len(janela) == 240
    assert int(np.argmax(janela.to_numpy())) == esperado


def test_recortar_janela_rejeita_serie_curta():
    with pytest.raises(ValueError):
        recortar_janela(_serie(np.ones(100)), horas=4)


def test_escalar_leva_o_pico_ao_alvo_preservando_a_forma():
    serie = _serie([100, 200, 450])
    escalada = escalar(serie, pico_alvo=90)
    assert escalada.max() == pytest.approx(90)
    assert escalada.attrs["fator"] == pytest.approx(0.2)
    np.testing.assert_allclose(escalada.to_numpy(), [20, 40, 90])


def test_escalar_rejeita_serie_zerada():
    with pytest.raises(ValueError):
        escalar(_serie([0, 0]))


def test_config_para_trace_usa_a_coluna_escalada(tmp_path):
    janela = _serie([100, 200, 450])
    salvar_csv(janela, escalar(janela), tmp_path / "nasa_4h.csv")
    config = config_para_trace("nasa", diretorio=tmp_path)
    np.testing.assert_allclose(config.serie_chegadas, [20, 40, 90])
    assert config.ruido_serie is False
    assert config.limite_slo == 1.0
    assert ConfigAmbiente().limite_slo == 2.0  # modo sintético não muda


def test_config_para_trace_rejeita_nome_desconhecido():
    with pytest.raises(ValueError):
        config_para_trace("dualphase")


@pytest.mark.parametrize("nome", ["nasa", "wc98"])
def test_series_processadas_versionadas(nome):
    tabela = ler_csv(nome)
    assert len(tabela) == 240
    assert (tabela["minuto"].diff().dropna() == pd.Timedelta("1min")).all()
    assert tabela["requisicoes_escaladas"].max() == pytest.approx(PICO_ALVO)
    # a coluna escalada é a original vezes um único fator
    fator = tabela["requisicoes_escaladas"] / tabela["requisicoes"]
    assert fator.max() == pytest.approx(fator.min(), rel=1e-4)
    assert config_para_trace(nome).serie_chegadas.shape == (240,)
