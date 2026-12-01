"""Ambiente com série de chegadas externa (SPEC, seção 8) e regressão do
modo sintético."""
import numpy as np
import pytest

from environment import Ambiente, ConfigAmbiente
from fuzzy_controller import controlador_padrao
from simulation import avaliar, simular


class _SemEscala:
    def decidir(self, observacao):
        return 0


@pytest.mark.parametrize(
    "config, seed, passos, esperado",
    [
        (None, 0, 500, {"slo_violations": 0.04, "cost": 1839.0, "fila_maxima": 103.0, "num_mudancas_escala": 181}),
        (
            ConfigAmbiente(pico_inicio=100, pico_duracao=30, pico_amplitude=40),
            42,
            300,
            {"slo_violations": 0.03, "cost": 1159.0, "fila_maxima": 133.0, "num_mudancas_escala": 122},
        ),
    ],
)
def test_modo_sintetico_identico_ao_anterior_a_extensao(config, seed, passos, esperado):
    # valores medidos no commit 62d550e, antes de existir serie_chegadas
    assert avaliar(controlador_padrao(), config=config, seed=seed, passos=passos) == pytest.approx(esperado)


def test_modo_sintetico_continua_com_500_passos_por_padrao():
    assert len(simular(_SemEscala()).estados) == 500


def test_chegadas_vem_da_serie_sem_ruido_independente_da_seed():
    serie = np.array([10.0, 20.5, 0.0, 95.0])
    for seed in (0, 123):
        resultado = simular(_SemEscala(), config=ConfigAmbiente(serie_chegadas=serie), seed=seed)
        np.testing.assert_array_equal(resultado.array("chegadas"), serie)


def test_numero_de_passos_e_o_tamanho_da_serie_por_padrao():
    config = ConfigAmbiente(serie_chegadas=np.full(37, 5.0))
    assert len(simular(_SemEscala(), config=config).estados) == 37
    assert avaliar(_SemEscala(), config=config)["cost"] == 37 * config.n_inicial
    assert len(simular(_SemEscala(), config=config, passos=10).estados) == 10


def test_passar_do_fim_da_serie_levanta_erro_claro():
    config = ConfigAmbiente(serie_chegadas=np.full(3, 5.0))
    with pytest.raises(IndexError, match="fim da série"):
        simular(_SemEscala(), config=config, passos=4)


def test_fila_evolui_a_partir_da_serie():
    config = ConfigAmbiente(serie_chegadas=np.array([50.0, 50.0, 0.0]), n_inicial=2)
    resultado = simular(_SemEscala(), config=config)
    np.testing.assert_allclose(resultado.array("q"), [0.0, 30.0, 60.0])


def test_ruido_poisson_opcional_depende_da_seed_e_e_reproduzivel():
    config = ConfigAmbiente(serie_chegadas=np.full(50, 40.0), ruido_serie=True)

    def chegadas(seed):
        ambiente = Ambiente(config=config, seed=seed)
        valores = []
        for _ in range(50):
            ambiente.observar()
            valores.append(ambiente.avancar(0).chegadas)
        return np.array(valores)

    np.testing.assert_array_equal(chegadas(1), chegadas(1))
    assert not np.array_equal(chegadas(1), chegadas(2))
    assert np.any(chegadas(1) != 40.0)


def test_comparar_configs_com_serie_nao_quebra():
    a = ConfigAmbiente(serie_chegadas=np.arange(3.0))
    assert a == ConfigAmbiente(serie_chegadas=np.arange(3.0))
