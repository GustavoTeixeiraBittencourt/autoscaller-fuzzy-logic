# Autoscaler fuzzy (malha fechada)

> Inteligência Computacional (CESUPA)
> Autor: Gustavo Teixeira Bittencourt de Oliveira

![demo da malha fechada: CPU, fila por instância e nº de instâncias reagindo a um pico de tráfego](docs/demo_malha_fechada.gif)

## Sumário

- [Visão geral](#visão-geral)
- [Parte 1 — Teórica](#parte-1--teórica)
  - [1.1 O problema](#11-o-problema)
  - [1.2 Por que lógica fuzzy](#12-por-que-lógica-fuzzy)
  - [1.3 Variáveis linguísticas e conjuntos fuzzy](#13-variáveis-linguísticas-e-conjuntos-fuzzy)
  - [1.4 Base de regras](#14-base-de-regras)
  - [1.5 Inferência Mamdani e defuzzificação](#15-inferência-mamdani-e-defuzzificação)
  - [1.6 Modelo do ambiente (malha fechada)](#16-modelo-do-ambiente-malha-fechada)
  - [1.7 Baselines e métricas de comparação](#17-baselines-e-métricas-de-comparação)
  - [1.8 Influência das entradas e das regras](#18-influência-das-entradas-e-das-regras-na-saída)
  - [1.9 Limitações](#19-limitações)
- [Parte 2 — Técnica](#parte-2--técnica)
  - [2.1 Estrutura do projeto](#21-estrutura-do-projeto)
  - [2.2 Como executar](#22-como-executar)
  - [2.3 Painel interno do fuzzy (bônus)](#23-painel-interno-do-fuzzy-bônus)
  - [2.4 Status do desenvolvimento](#24-status-do-desenvolvimento)
  - [2.5 Uso de IA generativa](#25-uso-de-ia-generativa)
- [Parte 3 — Extensão: workloads reais + NSGA-II](#parte-3--extensão-workloads-reais--nsga-ii)
  - [3.1 Objetivo e relação com o artigo](#31-objetivo-e-relação-com-o-artigo)
  - [3.2 Workloads](#32-workloads)
  - [3.3 Ambiente com trace e baseline](#33-ambiente-com-trace-e-baseline)
  - [3.4 NSGA-II](#34-nsga-ii)
  - [3.5 Como reproduzir](#35-como-reproduzir)
  - [3.6 Resultados](#36-resultados)
  - [3.7 Divergências em relação ao artigo](#37-divergências-em-relação-ao-artigo)
  - [3.8 Limitações da extensão](#38-limitações-da-extensão)

## Visão geral

Controlador fuzzy (Mamdani) que decide, a cada passo de tempo, quantas
instâncias de um servidor adicionar ou remover, com base no estado
observado do sistema (uso de CPU, tamanho da fila de requisições por
instância, tendência de curto prazo da carga). O ambiente (fila +
instâncias) evolui segundo um modelo determinístico (dado um seed); o
próximo estado realimenta o controlador no passo seguinte, formando a
malha fechada. Dois baselines (if/else por limiar de CPU, estilo
Kubernetes HPA, e PID) servem de referência para comparação.

Uma extensão (Parte 3) usa o NSGA-II para otimizar as funções de
pertinência desse controlador sobre traces reais (NASA-HTTP e WorldCup98),
replicando o método de um artigo de 2016.

Documentação complementar: [`docs/SPEC.md`](docs/SPEC.md) (especificação
completa) e [`docs/DECISOES.md`](docs/DECISOES.md) (decisões de modelagem
e perguntas prováveis de apresentação).

---

# Parte 1 — Teórica

## 1.1 O problema

Controlar, a cada passo de tempo discreto, o número de instâncias `n(t)`
de um servidor para manter a fila de requisições sob controle e a CPU numa
faixa saudável, reagindo também à tendência de curto prazo da carga. É um
problema clássico de *autoscaling* em nuvem: poucas instâncias violam o
SLO (fila longa, latência alta); instâncias demais custam dinheiro.

O desafio é agravado pelo **atraso de provisionamento**: uma instância
nova leva alguns passos para entrar em operação, então é preciso antecipar
a carga em vez de apenas reagir a ela.

## 1.2 Por que lógica fuzzy

A decisão "quantas instâncias adicionar" depende de limiares difusos e da
combinação de 3 variáveis correlacionadas (CPU, fila, tendência). Não há
um limiar único que separe "ok" de "sobrecarregado": a transição é
gradual, e o operador humano raciocina em termos como *"CPU meio alta, mas
a fila está caindo, então espera"*.

- **PID puro** enxerga apenas uma variável de erro.
- **Limiares if/else rígidos** oscilam nas bordas (CPU 69% vs 71% gera
  decisões opostas).
- **Regras linguísticas (Mamdani)** capturam o raciocínio combinado das
  três entradas com transições suaves.

## 1.3 Variáveis linguísticas e conjuntos fuzzy

**Entradas**

| Variável | Domínio | Unidade | Conjuntos (forma) |
|---|---|---|---|
| `cpu` | [0, 100] | % de utilização média | baixa (trapézio 0/0/30/50), média (triângulo 30/50/70), alta (trapézio 50/70/100/100) |
| `fila` | [0, 50] | requisições em espera **por instância** (`q/n`) | pequena (trapézio 0/0/5/15), média (triângulo 5/15/25), grande (trapézio 15/25/50/50) |
| `tendencia` | [-20, 20] | variação suavizada (EMA) da taxa de chegada, req/passo | caindo (trapézio -20/-20/-8/0), estável (triângulo -8/0/8), subindo (trapézio 0/8/20/20) |

**Saída**

| Variável | Domínio | Unidade | Conjuntos (forma) |
|---|---|---|---|
| `delta_instancias` | [-3, 3] | instâncias (arredondado após o centroide) | remover_muito (trapézio -3/-3/-2/-1), remover (triângulo -2/-1/0), manter (triângulo -1/0/1), adicionar (triângulo 0/1/2), adicionar_muito (trapézio 1/2/3/3) |

Justificativas de modelagem:

- **Formas:** extremos em trapézio (saturam no limite do domínio: "muito
  alto" não fica mais alto além de um ponto); meio em triângulo (pico
  único, pois "médio"/"estável" é uma faixa estreita de equilíbrio).
- **Limites:** seguem a prática de autoscaling (setpoint de CPU em
  60–70%) e foram ajustados observando a faixa real produzida pelo
  ambiente simulado, não escolhidos a priori.
- **Fila normalizada por instância (`q/n`):** 100 requisições atrás de 10
  instâncias é bem diferente de 100 atrás de 2; a normalização torna o
  critério independente da escala atual do sistema.

## 1.4 Base de regras

27 regras (3×3×3) construídas por um critério explícito e verificável, não
"no olho", garantindo coerência e ausência de buracos:

```
score = nivel(cpu) + nivel(fila) + nivel(tendencia)   # cada nível em {-1, 0, +1}
score <= -2  -> remover_muito
score == -1  -> remover
score ==  0  -> manter
score ==  1  -> adicionar
score >=  2  -> adicionar_muito
```

`nivel` é -1 para o conjunto "baixo" (baixa/pequena/caindo), 0 para o
"médio" (média/média/estável) e +1 para o "alto" (alta/grande/subindo).
Regras-chave:

| Antecedente | Consequente | Intuição |
|---|---|---|
| `cpu=alta, fila=grande, tendencia=subindo` | adicionar_muito | pico claro, reação máxima |
| `cpu=baixa, fila=pequena, tendencia=caindo` | remover_muito | ociosidade clara, economiza custo |
| `cpu=alta, fila=pequena, tendencia=caindo` | remover | evita oscilação: CPU alta momentânea, fila vazia e carga já caindo |
| `cpu=média, fila=média, tendencia=estável` | manter | ponto de equilíbrio |

## 1.5 Inferência Mamdani e defuzzificação

Etapas a cada passo de tempo:

1. **Fuzzificação:** cada entrada nítida recebe um grau de pertinência em
   cada conjunto da sua variável.
2. **Avaliação das regras:** o antecedente de cada regra combina os graus
   (operador E = mínimo) e define a força de disparo.
3. **Agregação:** os conjuntos de saída recortados pela força de cada
   regra são unidos (máximo).
4. **Defuzzificação por centroide:** o centro de gravidade do conjunto
   agregado vira o valor nítido de `delta_instancias`, arredondado para
   inteiro.

**Por que Mamdani e não Sugeno?** As regras são linguísticas e simétricas
nas 3 entradas, e a saída precisa ser interpretável/inspecionável no
painel interno; Sugeno daria uma saída numérica direta por regra,
perdendo a legibilidade do conjunto agregado.

**Por que centroide?** É a defuzzificação mais suave: pequenas variações
nas entradas mudam a saída continuamente, evitando saltos bruscos de `n`
e dando uma função objetivo mais bem comportada para a otimização por
NSGA-II (Parte 3).

## 1.6 Modelo do ambiente (malha fechada)

Passos discretos `t = 0, 1, 2, ...`:

- `capacidade`: 10 requisições atendidas por instância por passo;
  `n_min = 1`, `n_max = 10`.
- `chegadas(t) = base + amplitude * sin(2π t / periodo) + Poisson(ruido) [+ pico(t)]`
  — carga "dia/noite" (`base=30`, `amplitude=15`, `periodo=100`), ruído
  Poisson e pico de tráfego configurável.
- `atendidas(t) = min(q(t) + chegadas(t), n(t) * capacidade)`
- `q(t+1) = max(0, q(t) + chegadas(t) - n(t) * capacidade)`
- `cpu(t) = min(100, 100 * atendidas(t) / (n(t) * capacidade))`
- `tendencia(t)`: EMA de `chegadas` (`alpha=0.3`) menos a EMA no passo
  anterior.
- **Atraso de provisionamento:** aumentos de `n` só valem `k=3` passos
  após a decisão; reduções são imediatas. É esse atraso que torna o
  controle não-trivial: reagir tarde custa SLO, reagir forte demais com
  antecedência custa dinheiro.
- **SLO:** espera estimada `q(t) / (n(t) * capacidade)` acima de
  `limite_slo = 2.0` passos conta como violação. (Na extensão com traces
  reais, [Parte 3](#33-ambiente-com-trace-e-baseline), o limite é 1.0 e as
  chegadas vêm de uma série externa, sem ruído.)

## 1.7 Baselines e métricas de comparação

Controladores comparados (mesma interface `decidir(observacao) -> delta`):

1. **Fuzzy Mamdani** (este projeto)
2. **if/else por limiar** (estilo Kubernetes HPA: compara a CPU a limites
   fixos)
3. **PID** sobre o erro `setpoint_cpu − cpu(t)` (setpoint 65%)

Métricas (`metrics.py`):

| Métrica | Significado |
|---|---|
| `pct_violacao_slo` | % de passos com violação de SLO |
| `custo` | soma de `n(t)` na simulação (proxy de instância×tempo) |
| `fila_maxima` | pico de `q(t)` |
| `num_mudancas_escala` | passos com `delta != 0` (proxy de oscilação) |
| `tempo_recuperacao` | passos entre o fim do pico e a CPU ficar abaixo do setpoint por 5 passos consecutivos |

## 1.8 Influência das entradas e das regras na saída

Como a base de regras usa `score = nivel(cpu) + nivel(fila) + nivel(tendencia)`,
**as três entradas influenciam a saída por construção**: mudar o conjunto
dominante de qualquer uma delas, com as outras fixas, move o `score` em
até ±1 nível e pode trocar o rótulo de saída. Nenhuma entrada é
redundante, e nenhuma decide sozinha.

**Papel de cada entrada**

| Entrada | O que informa | Efeito típico na decisão |
|---|---|---|
| `cpu` | utilização atual da capacidade | sinal principal de saturação ou ociosidade; sozinha é ambígua (CPU alta pode ser um pico passageiro) |
| `fila` (por instância) | acúmulo já ocorrido, ou seja, o dano ao SLO | confirma a saturação; fila grande pesa a favor de adicionar mesmo com CPU média |
| `tendencia` | para onde a carga está indo | antecipa: permite reagir antes de a fila crescer (importante com atraso de provisionamento) e segurar a escala quando a carga já está caindo |

**Exemplos de como as regras combinam as entradas** (valores do `score`
da base de regras):

| `cpu` | `fila` | `tendencia` | score | Saída | Leitura |
|---|---|---|---|---|---|
| alta | grande | subindo | +3 | adicionar_muito | pico claro: as três concordam |
| baixa | pequena | caindo | −3 | remover_muito | ociosidade clara: as três concordam |
| alta | pequena | caindo | −1 | remover | `tendencia` e `fila` vencem a `cpu`: evita escalar por um pico já em queda |
| média | grande | subindo | +2 | adicionar_muito | CPU não está alta ainda, mas fila e tendência antecipam o problema |
| baixa | grande | estável | 0 | manter | sinais conflitantes se cancelam: não há razão para agir |
| média | média | estável | 0 | manter | ponto de equilíbrio |

Pontos que a análise evidencia:

- **Antecipação vs. reação.** Só o `tendencia` permite agir antes de a
  `fila` crescer. É a entrada que mais ajuda contra o atraso de
  provisionamento de 3 passos. Sem ela, o controlador seria puramente
  reativo, como o if/else por CPU.
- **Redução de oscilação.** Quando `cpu` alta coincide com `fila`
  pequena e `tendencia` caindo, o controlador remove em vez de manter ou
  adicionar. É o caso que faz o limiar rígido oscilar nas bordas.
- **Transição suave.** Como os conjuntos se sobrepõem, várias regras
  disparam ao mesmo tempo com graus diferentes; o centroide interpola
  entre os rótulos em vez de saltar. O painel interno (seção 2.3) mostra
  quais regras disparam e com que força em cada decisão.
- **Pesos iguais por construção.** O critério do `score` trata as três
  entradas com a mesma importância. A análise de sensibilidade abaixo
  mede quanto cada uma realmente pesa na saída.

**Análise de sensibilidade** (controlador padrão, saída contínua antes do
arredondamento; reprodutível com `python scripts/analise_sensibilidade.py`)

*(a) Uma entrada por vez*, partindo do ponto de equilíbrio
(`cpu=50`, `fila=15`, `tendencia=0`, saída = 0), variando uma entrada ao
longo de todo o seu domínio:

| Entrada | Valores testados | Saída (de baixo para cima) | Amplitude |
|---|---|---|---|
| `cpu` | 0, 25, 50, 75, 100 | −1,00; −1,00; 0,00; +1,00; +1,00 | 2,00 |
| `fila` | 0, 12,5, 25, 37,5, 50 | −1,00; −0,29; +1,00; +1,00; +1,00 | 2,00 |
| `tendencia` | −20, −10, 0, 10, 20 | −1,00; −1,00; 0,00; +1,00; +1,00 | 2,00 |

*(b) Contribuição global*: grade 15×15×15 sobre os três domínios
(3375 pontos). Saída entre −2,22 e +2,22, variância total 1,724. A tabela
mostra a fração da variância explicada por cada entrada isoladamente
(efeito principal, variância das médias condicionais ÷ variância total):

| Entrada | Fração da variância |
|---|---|
| `cpu` | 34,7% |
| `tendencia` | 34,7% |
| `fila` | 28,2% |
| Interações (resto) | ≈ 2,4% |

Leitura dos resultados:

- **Todas as entradas influenciam a saída de forma relevante** (cada uma
  explica de 28% a 35% da variância, e nenhuma é desprezível), como
  esperado do critério do `score`.
- **`cpu` e `tendencia` pesam igual** (34,7% cada); `fila` pesa um pouco
  menos (28,2%). A diferença vem da forma dos conjuntos: a `fila` satura
  cedo, pois a partir de ≈25 req/instância ("grande" já plena) a saída já
  está no máximo, e a metade superior do domínio (25–50) quase não
  acrescenta informação.
- **O efeito é aproximadamente aditivo**: as interações respondem por
  apenas ≈ 2,4% da variância, coerente com uma regra construída como soma
  de níveis. A não linearidade aparece na saturação dos extremos, não em
  combinações complexas entre entradas.
- **A saída global (±2,22) fica abaixo do limite do domínio (±3)**, porque
  o centroide sobre conjuntos agregados sobrepostos não alcança os
  extremos; para chegar perto de ±3 seria preciso reposicionar os
  conjuntos de saída. Isso é mais uma limitação do centroide do que um
  erro.

## 1.9 Limitações

Os resultados devem ser lidos com estas ressalvas:

- **Ambiente simulado.** A "física" é um modelo simples (fila determinística
  dado o seed, ruído Poisson, capacidade fixa de 10 req/instância). Não há
  heterogeneidade de instâncias, falhas, latência de rede nem carga real;
  conclusões sobre desempenho valem para esse modelo, não para produção.
- **Perfil de carga restrito.** Senoide "dia/noite" + um pico configurável.
  Outros padrões (rajadas repetidas, quedas bruscas, sazonalidade
  múltipla) não foram avaliados.
- **Atraso de provisionamento fixo (`k=3`).** Na realidade o tempo de boot
  varia; o controlador não modela esse atraso explicitamente, apenas se
  beneficia da entrada `tendencia` para antecipar a carga.
- **Parâmetros escolhidos à mão.** Formas, limites das funções de
  pertinência e a base de regras (critério do `score`, que pesa as três
  entradas igualmente) foram ajustados por inspeção, não otimizados. Pesos
  iguais podem não ser ideais: por exemplo, a fila talvez devesse pesar
  mais que a CPU. A [Parte 3](#parte-3--extensão-workloads-reais--nsga-ii)
  otimiza só as funções de pertinência com NSGA-II; as regras continuam
  escritas à mão.
- **Saída discretizada.** O centroide é arredondado para inteiro e limitado
  a `[-3, 3]`, o que limita a velocidade máxima de reação a picos muito
  maiores que o testado.
- **Comparação com baselines.** O PID e o if/else usam parâmetros
  razoáveis, mas não sintonizados exaustivamente; uma sintonia melhor
  poderia reduzir a vantagem (ou a desvantagem) do fuzzy. Os resultados
  vêm de poucos seeds, sem teste estatístico de significância.
- **Métrica de custo simplificada.** `custo` é a soma de `n(t)` (proxy de
  instância×tempo), sem custo de transição, preço por tipo de instância ou
  penalidade financeira de violar o SLO.
- **Sem validação formal da estabilidade.** A estabilidade da malha é
  avaliada empiricamente (oscilação via `num_mudancas_escala`), não por
  análise teórica.

---

# Parte 2 — Técnica

## 2.1 Estrutura do projeto

```
fuzzy-autoscaler/
├── README.md
├── AI_USAGE_LOG.md
├── requirements.txt
├── src/
│   ├── fuzzy_controller.py     # variáveis, regras, inferência
│   ├── environment.py          # dinâmica do ambiente (fila/instâncias)
│   ├── simulation.py           # loop de realimentação
│   ├── baselines.py            # controladores if/else e PID
│   ├── metrics.py              # métricas de desempenho
│   ├── workloads.py            # traces NASA e WorldCup98 (Parte 3)
│   ├── otimizacao.py           # NSGA-II das funções de pertinência (Parte 3)
│   └── viz/
│       ├── realtime.py         # animação em tempo real
│       └── inner_panel.py      # painel interno do fuzzy (pertinências etc.)
├── scripts/
│   ├── analise_sensibilidade.py  # sensibilidade das entradas (seção 1.8)
│   ├── baixar_traces.py          # download dos traces brutos (Parte 3)
│   ├── preparar_workloads.py     # janelas, escala, CSVs e Fig. 4 (Parte 3)
│   ├── rodar_experimentos.py     # NSGA-II com 5 seeds e tabelas (Parte 3)
│   └── plotar_consolidado.py     # frentes de Pareto consolidadas (Parte 3)
├── data/                        # séries processadas (data/raw não versionado)
├── notebooks/
│   └── projeto_fuzzy.ipynb
├── tests/
├── docs/                        # figuras, GIF, vídeo
│   └── resultados/              # rodada final do NSGA-II (Parte 3)
└── outputs/                     # saídas geradas (não versionadas)
```

## 2.2 Como executar

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

Rodar a suíte de testes (a partir da raiz do projeto; leva alguns minutos,
porque alguns testes rodam o NSGA-II em escala reduzida):

```bash
pytest
```

Os comandos da extensão (traces reais e NSGA-II) estão na seção
[3.5](#35-como-reproduzir).

Abrir o notebook final (já executado, com os resultados salvos — basta
abrir para ler, ou rodar `Kernel > Restart & Run All` para reproduzir):

```bash
jupyter notebook notebooks/projeto_fuzzy.ipynb
```

Usar os módulos diretamente em um script/REPL (a partir da raiz, com
`src/` no `PYTHONPATH` — é o que `conftest.py` já faz para os testes e a
primeira célula do notebook faz via `sys.path.insert`):

```python
from environment import ConfigAmbiente
from fuzzy_controller import controlador_padrao
from simulation import simular, plotar_evolucao

cfg = ConfigAmbiente(pico_inicio=80, pico_duracao=30, pico_amplitude=60.0)
resultado = simular(controlador_padrao(), config=cfg, seed=0, passos=200)
plotar_evolucao(resultado, config=cfg, titulo="exemplo").savefig("outputs/evolucao.png")
```

Gerar o GIF de demonstração e os painéis internos em `docs/` (os arquivos
já versionados foram gerados assim):

```python
from environment import ConfigAmbiente
from fuzzy_controller import controlador_padrao
from viz.inner_panel import figura_painel_interno
from viz.realtime import gerar_gif_demo

cfg = ConfigAmbiente(pico_inicio=60, pico_duracao=30, pico_amplitude=60.0)
gerar_gif_demo(controlador_padrao(), config=cfg, seed=1, passos=180, salvar_em="docs/demo_malha_fechada.gif")
figura_painel_interno(controlador_padrao(), {"cpu": 90.0, "fila": 35.0, "tendencia": 14.0},
                      salvar_em="docs/painel_interno_pico.png")
```

## 2.3 Painel interno do fuzzy (bônus)

`src/viz/inner_panel.py` reconstrói a inferência Mamdani passo a passo
(graus de pertinência de cada entrada, regras disparadas, conjunto
agregado de saída e centroide) para uma observação específica — útil para
inspecionar/explicar uma decisão do controlador. Exemplo com tráfego em
pico (`cpu=90`, `fila=35`, `tendencia=14`, decide `+2`):

![painel interno do fuzzy para um cenário de pico de tráfego](docs/painel_interno_pico.png)

## 2.4 Status do desenvolvimento

- [x] Fase 0 — Estrutura do projeto, ambiente e dependências
- [x] Fase 1 — Controlador fuzzy Mamdani (`fuzzy_controller.py`) e testes
- [x] Fase 2 — Modelo do ambiente (`environment.py`) e testes
- [x] Fase 3 — Loop de malha fechada (`simulation.py`) e gráficos estáticos
- [x] Fase 4 — Baselines (if/else, PID) e tabela comparativa (`baselines.py`, `metrics.py`)
- [x] Fase 5 — Visualização em tempo real (`viz/realtime.py`) e painel interno do fuzzy (`viz/inner_panel.py`) (bônus)
- [x] Fase 6 — Notebook final (`notebooks/projeto_fuzzy.ipynb`)
- [x] Fase 7 — README completo e declaração de IA (vídeo de demonstração: gravação pendente pelo autor)
- [x] Fase 8 — Extensão: workloads reais (`workloads.py`), NSGA-II (`otimizacao.py`), experimentos com 5 seeds e resultados em `docs/resultados/` (Parte 3)

## 2.5 Uso de IA generativa

Este projeto foi desenvolvido com apoio de IA generativa (Claude Code) em
papel par de programação, além de estar testando o modo de implementação do Spec-Driven-Development (SDD). Detalhes de uso sessão a sessão estão em [`AI_USAGE_LOG.md`](AI_USAGE_LOG.md); a declaração formal consta no
início do notebook final. A extensão da Parte 3 também foi feita com o
Claude Code, e o log registra, entre outros pontos, que a seção do SPEC
foi escrita depois de o código ter começado, e um bug da IA que foi
corrigido.

---

# Parte 3 — Extensão: workloads reais + NSGA-II

## 3.1 Objetivo e relação com o artigo

O autoscaler das partes 1 e 2 serve de base para um trabalho de
metaheurísticas: replicar o **método** de Ullah, Li, Hussain e Shen,
["Genetic optimization of fuzzy membership functions for cloud resource
provisioning"](https://amjad-ullah.netlify.app/publication/conference-paper/3/3.pdf)
(IEEE SSCI 2016). No artigo, o NSGA-II otimiza as funções de pertinência de
um controlador fuzzy com dois objetivos, **violação de SLO** e **custo**,
sobre traces reais (NASA-HTTP e WorldCup98). Aqui o mesmo método é aplicado
ao controlador deste projeto.

Replica-se o método, **não os números absolutos**: o ambiente é outro
(simulador próprio em Python, em vez do CloudSim), a arquitetura do fuzzy é
outra e a métrica de SLO não é a mesma (ver [3.7](#37-divergências-em-relação-ao-artigo)).
As decisões e a análise completa estão em [`docs/SPEC.md`](docs/SPEC.md)
(seção 8) e [`docs/DECISOES.md`](docs/DECISOES.md).

## 3.2 Workloads

| | NASA-HTTP | WorldCup98 |
|---|---|---|
| Fonte | [Internet Traffic Archive](https://ita.ee.lbl.gov/html/contrib/NASA-HTTP.html) | [Internet Traffic Archive](https://ita.ee.lbl.gov/html/contrib/WorldCup.html) |
| Arquivo | log de julho/1995 (ASCII) | `wc_day78_2.gz`: final da Copa, 12/07/1998 (binário) |
| Janela de 4 h | 13/07/1995 07:49–11:48 | 12/07/1998 20:00–23:59 |
| Requisições/min (mín / média / máx) | 6 / 190 / 405 | 10.342 / 21.623 / 41.955 |
| Fator de escala | 0,2222 | 0,002145 |

- **Leitura** (`src/workloads.py`): a NASA é lida linha a linha, descartando
  linhas malformadas (1 em 1.891.715); o WorldCup é lido direto com numpy,
  em registros binários de 20 bytes *big-endian*.
- **Janela:** 240 minutos centrados no minuto de maior tráfego (o artigo não
  informa quais dias nem janelas usou).
- **Escala:** linear, levando o pico a **90 requisições por passo**, perto do
  limite do simulador (`n_max × capacidade = 100`), para o controlador
  precisar escalar de verdade. `tendencia` fica dentro do domínio fuzzy nos
  dois traces; `fila` passa de 50 em 2,9% dos passos da NASA.
- As séries processadas estão versionadas em `data/nasa_4h.csv` e
  `data/wc98_4h.csv`. A figura abaixo, no formato da Fig. 4 do artigo, usa
  os valores **originais** (antes da escala).

![workloads reais: WorldCup98 e NASA-HTTP, requisições por minuto em 4 horas](docs/fig4_workloads.png)

O terceiro workload do artigo ("Dualphase") não tem fonte publicada e ficou
de fora.

## 3.3 Ambiente com trace e baseline

`ConfigAmbiente(serie_chegadas=...)` troca a senoide/Poisson/pico por uma
série externa: 1 passo = 1 minuto, **sem ruído** (as chegadas são as
requisições reais) e com o número de passos igual ao tamanho da série.
`config_para_trace("nasa" | "wc98")` devolve o ambiente pronto. O modo
sintético continua funcionando como antes (há teste de regressão).

O limite de SLO nos traces é **1 minuto** (no modo sintético continua 2).
Com 2 minutos, o fuzzy manual não violava nenhum passo no WorldCup, e o
desvio relativo do SLO ficava indefinido. A escolha foi feita **depois** de
medir essa sensibilidade, e isso está registrado em
[`docs/DECISOES.md`](docs/DECISOES.md).

**Baseline** (fuzzy manual da Parte 1, 240 passos):

| Workload | Custo | Violação de SLO |
|---|---|---|
| NASA | 1214 | 17,92% (43 passos) |
| WorldCup98 | 1309 | 5,42% (13 passos) |

## 3.4 NSGA-II

`src/otimizacao.py`, com [pymoo](https://pymoo.org/) 0.6.2:

- **Problema:** 14 variáveis reais (os pontos das funções de pertinência, no
  vetor de `params_to_controller`), limitadas aos domínios das variáveis
  fuzzy. Dois objetivos a minimizar: `slo_violations` e `cost`, vindos de
  `avaliar()`. As 27 regras não mudam.
- **Operadores:** SBX (probabilidade 0,9, η = 15) e mutação polinomial
  (η = 20, probabilidade 1/14), população **40** e **30 gerações**
  (1200 avaliações por execução).
- **Reparo:** o `repair()` do controlador é aplicado pelo pymoo antes de
  avaliar, para que cruzamento e mutação não gerem funções fora de ordem.
  Controladores que não conseguem defuzzificar recebem a pior pontuação.
- **Paralelismo:** a avaliação da população usa até 16 processos (cada
  avaliação leva ~2 s em série). O resultado não depende do número de
  processos.
- **Soluções extraídas** de cada frente (como na Tabela III do artigo):
  melhor em custo, melhor em SLO e **combinada**. Duas definições de
  "combinada" são calculadas: a do artigo (menor `RPD_custo + RPD_slo`) e a
  mais próxima do ponto ideal, com os objetivos normalizados.
- **RPD** (desvio percentual relativo): `(otimizado − baseline) / baseline × 100`;
  **negativo = melhoria**.

## 3.5 Como reproduzir

Tudo a partir da raiz do projeto, com as dependências instaladas
(`pip install -r requirements.txt`):

```bash
# 1. baixar os traces brutos (~64 MB; o servidor é lento; retoma se cair)
python scripts/baixar_traces.py

# 2. gerar data/*.csv e docs/fig4_workloads.png (os CSVs já estão versionados)
python scripts/preparar_workloads.py

# 3. medir a baseline manual nos dois traces
python scripts/rodar_experimentos.py --apenas-baseline

# 4. piloto: 1 execução na NASA (~5 min)
python scripts/rodar_experimentos.py --traces nasa --seeds 1 --saida outputs/piloto

# 5. rodada completa: 5 seeds por trace (~51 min na máquina usada)
python scripts/rodar_experimentos.py --traces nasa --saida outputs/final/nasa
python scripts/rodar_experimentos.py --traces wc98 --saida outputs/final/wc98

# 6. gráfico consolidado das frentes
python scripts/plotar_consolidado.py --entrada outputs/final --saida docs/resultados/pareto_consolidado.png
```

Cada execução grava a frente de Pareto (`.csv`), os dados da rodada (`.json`)
e um gráfico; as tabelas saem em CSV e Markdown. As seeds do NSGA-II são
1 a 5. Os resultados da rodada final estão versionados em
[`docs/resultados/`](docs/resultados/), com o computador, as versões das
bibliotecas e os logs.

## 3.6 Resultados

Cinco seeds por trace; média das cinco (tabelas completas, com desvio padrão,
melhor e pior, em [`docs/resultados/tabelas.md`](docs/resultados/tabelas.md)):

| Trace (baseline) | Solução | Custo | RPD custo | Violação de SLO | RPD SLO |
|---|---|---|---|---|---|
| NASA (1214; 17,92%) | Combinada (artigo) | 1317 ± 59 | +8,50% | 2,50% ± 1,93 | −86,05% |
| | Combinada (ponto ideal) | 1103 ± 7 | −9,11% | 16,17% ± 4,19 | −9,77% |
| WorldCup98 (1309; 5,42%) | Combinada (artigo) | 1222 ± 18 | −6,63% | 0,00% | −100% |
| | Combinada (ponto ideal) | 1141 ± 5 | −12,85% | 11,58% ± 1,36 | +113,85% |

![frentes de Pareto das 5 seeds por workload, com o fuzzy manual marcado](docs/resultados/pareto_consolidado.png)

- Nos dois traces, **todas as seeds** encontraram soluções melhores que a
  baseline nos dois objetivos ao mesmo tempo (NASA: 4 a 8 por frente;
  WorldCup98: 5 a 9).
- No **WorldCup98**, a combinada do artigo zera a violação **e** reduz o
  custo nas 5 seeds.
- Na **NASA**, a combinada do artigo reduz muito a violação, mas custa mais
  que a baseline nas 5 seeds, ou seja, há uma troca entre os objetivos.
- A combinada pelo **ponto ideal** é sensível aos extremos da frente: viola
  mais que a baseline em todas as seeds do WorldCup98 e em 2 das 5 da NASA.
- A "melhor em custo" é degenerada nos dois traces (viola em quase todo
  passo), e zerar a violação na NASA custa cerca de 45% a mais.
- Em 12.000 avaliações, 3 controladores não defuzzificaram e foram
  penalizados.

## 3.7 Divergências em relação ao artigo

| Aspecto | Artigo | Este projeto |
|---|---|---|
| Ambiente | CloudSim (Java) | simulador próprio em Python (fila de fluxo, passo de 1 min) |
| Fuzzy | supervisor de 13 regras que escolhe entre 3 controladores integrais | decide direto o Δ de instâncias (27 regras; CPU, fila/instância, tendência) |
| Cromossomo | 64 bits, 17 parâmetros de pertinência e o operador de defuzzificação | 14 genes reais; defuzzificação fixa (centroide) |
| Restrições | indivíduos inválidos descartados e substituídos | indivíduos reparados |
| NSGA-II | população e probabilidade de cruzamento adaptativas | NSGA-II padrão do pymoo |
| SLO | job com execução acima de 1 s (serviço de 10 a 500 ms) | passo com espera estimada acima de 1 min |
| Custo | "$", pelo tempo de uso das VMs | soma de instâncias por passo |
| Parâmetros do GA, nº de execuções, janelas e escala | não informados | população 40, 30 gerações, 5 seeds, janela de 4 h no pico, pico escalado para 90 |
| Workloads | NASA, WorldCup98 e "Dualphase" | só NASA e WorldCup98 |

Um ponto que não consegui reproduzir: a Fig. 4(b) do artigo mostra a NASA
entre cerca de 15 e 40 **mil** requisições por minuto, mas no log público de
julho/1995 o maior minuto tem 405. Há mais detalhes em
[`docs/DECISOES.md`](docs/DECISOES.md).

## 3.8 Limitações da extensão

- **Mesma janela para otimizar e avaliar.** Não sei se as soluções
  generalizam para outro dia ou outro trace.
- **Poucas seeds e sem teste estatístico.** São 5 execuções por trace.
- **Avaliação determinística.** Nos traces não há ruído, então as seeds medem
  a variabilidade da busca, não a do ambiente.
- **Limite de SLO escolhido depois de ver os dados.** Com 2 minutos, o
  WorldCup98 não tinha violação na baseline. Além disso, a base do RPD de
  SLO nesse trace é de só 13 passos.
- **Métrica de SLO diferente da do artigo**, mais grossa (um passo com muitas
  requisições pesa como um com poucas) e com limite mais folgado (1 min
  contra 1 s).
- **Resultados de uma única máquina** (i9-13900HX). Os tempos variam muito
  conforme a máquina e o momento.
- **Só as funções de pertinência são otimizadas.** As regras continuam
  escritas à mão.
