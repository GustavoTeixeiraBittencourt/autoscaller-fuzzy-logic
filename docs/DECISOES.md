# Decisões de modelagem (para estudo/apresentação)

Este arquivo registra, em linguagem simples, cada decisão de modelagem do
projeto: o que foi escolhido, por quê, e qual alternativa foi descartada.
Serve de apoio para eu estudar e defender o trabalho na apresentação, já
que faltei às aulas de fuzzy.

## Fase 1 — Controlador fuzzy

### Por que 3 entradas e não só CPU?

Um autoscaler que olha só para CPU reage tarde: a CPU só sobe depois que a
fila já começou a acumular. `fila` dá um sinal de pressão mais direto (e
atrasado de forma diferente da CPU) e `tendencia` antecipa o que vai
acontecer nos próximos passos. Usar as 3 juntas é o que justifica o fuzzy
em vez de um controlador de uma variável só (ex.: PID simples no erro de
CPU, que é um dos baselines).

### Por que `fila` é normalizada por instância (`q/n`) e não em valor absoluto?

100 requisições na fila atrás de 10 instâncias é tranquilo; 100
requisições atrás de 2 instâncias é colapso. Se eu usasse o valor
absoluto, o controlador precisaria "saber" quantas instâncias existem para
interpretar a fila corretamente — mas isso não é informação fuzzy, é
aritmética, então eu tiro essa conta fora do controlador e entrego a ele
já a grandeza certa (fila por instância).

### Por que trapézio nas pontas e triângulo no meio?

Trapézio nas pontas: depois de um certo ponto, "mais CPU" não é mais
diferente de "muito mais CPU" para a decisão — então a pertinência satura
em 1 (plateau), não cai de novo. Triângulo no meio: "médio"/"estável" é um
estado de equilíbrio estreito, não uma faixa larga — por isso tem um pico
único em vez de um platô.

### Por que os limites são 30/50/70 (CPU), 5/15/25 (fila), -8/0/8 (tendência)?

Para CPU, segui a prática comum de autoscaling: setpoint em torno de
60–70% de utilização, por isso o conjunto "alta" já começa a ganhar peso a
partir de 50% e tem pico em 70%. Para fila e tendência, os valores da Fase
1 são estimativas iniciais plausíveis (fila: poucas requisições por
instância é "pequena", acima de ~25 por instância já é fila grande;
tendência: ±8 req/passo como "mudança perceptível" dado o ruído esperado).
Na Fase 3, depois de rodar o ambiente simulado, confirmei (ou ajustei) esses
limites observando a faixa real de `fila` e `tendencia` produzida, para
garantir que os 3 conjuntos de cada variável realmente se sobrepõem na
faixa de operação normal — ver a atualização desta seção abaixo.

### Por que a base de regras é "soma dos níveis" e não escrita regra a regra?

Porque escrever 27 regras à mão, uma por uma, é fácil de deixar buraco ou
inconsistência (ex.: duas combinações parecidas com saídas contraditórias
sem motivo). Em vez disso, defini um critério único — cada entrada vale
-1 (baixo), 0 (médio) ou +1 (alto); a soma dos 3 níveis (-3 a +3) decide a
categoria de saída. Isso garante, por construção, que: (1) toda combinação
tem exatamente uma regra, (2) regras "parecidas" produzem saídas
"parecidas" (sem contradição), e (3) eu consigo justificar qualquer regra
específica recalculando a soma, em vez de dizer "porque pareceu certo".

### Por que Mamdani e não Sugeno?

Sugeno seria mais rápido computacionalmente (saída é uma função direta das
entradas, sem defuzzificação de um conjunto agregado), mas perde a
inspecionabilidade: o bônus de painel interno mostra o conjunto fuzzy
agregado da saída e o centroide — isso só existe em Mamdani. Como o
projeto pede esse painel e a lauda pede "mostrar que toda entrada muda a
saída" de forma visual, Mamdani é a escolha certa aqui.

### Por que centroide e não `mom`/`bisector`?

Centroide é a defuzzificação mais suave: pequenas mudanças em qualquer
entrada mudam a saída continuamente (sem saltos). Isso importa de duas
formas: (1) na malha fechada, evita que o número de instâncias "pule" de
forma abrupta por uma mudança pequena de CPU; (2) a extensão futura com
NSGA-II otimiza parâmetros das funções de pertinência — uma função objetivo
suave é mais fácil de otimizar do que uma com descontinuidades.

### Por que a saída só é arredondada depois do centroide?

O centroide devolve um número contínuo (ex.: 1.4 instâncias). Arredondar
antes de calcular o centroide (ex.: arredondar cada conjunto de saída)
destruiria a suavidade do resultado; arredondar só no fim é a prática
padrão em controle fuzzy quando a variável de atuação é discreta por
natureza (não dá para ligar "1.4 instância").

## Fase 2 — Ambiente

### Por que `atendidas(t) = min(q(t) + chegadas(t), n(t)·capacidade)` em vez de só `chegadas(t)`?

Porque a fila existe justamente para representar trabalho acumulado: se eu
ignorasse `q(t)` no cálculo de quanto é atendido, a fila nunca
descarregaria mais rápido do que a chegada do próprio passo, mesmo com
capacidade sobrando. Com essa fórmula, quando há capacidade de sobra, o
sistema "come" tanto a fila atrasada quanto a chegada nova do passo.

### Por que o aumento de instâncias tem atraso e a redução não?

Isso imita o mundo real: provisionar uma instância nova (boot, imagem,
health check) leva minutos; desligar uma é imediato. Esse atraso
assimétrico (`atraso_provisionamento=3` passos só para aumentos) é
intencional e é o que torna o problema de controle não-trivial — reagir
tarde a um pico custa violação de SLO, porque a capacidade extra só chega
depois.

### Por que o sistema passa boa parte do tempo com CPU em 100%, mesmo sem pico de tráfego?

Validei isso simulando o controlador fuzzy padrão por 500 passos sem pico
(seed fixo): a CPU fica em 100% cerca de metade do tempo. Isso não é um
bug — é consequência de três escolhas deliberadas: (1) `chegadas(t)` usa
ruído Poisson (desvio padrão ≈ √média), então qualquer número de
instâncias "just right" para a média vai ser insuficiente em ~metade dos
passos só por variância estatística; (2) o controlador fuzzy, do jeito que
foi desenhado, não mantém uma margem de segurança grande (ele reage à CPU
alta, não tenta ficar permanentemente ocioso) porque isso tem custo
(mais instâncias = mais dinheiro); (3) o atraso de provisionamento
atrasa a correção. Decidi manter esse comportamento em vez de "suavizar"
o ambiente para a CPU parecer mais estável, porque é exatamente a tensão
custo×SLO que justifica a extensão futura com NSGA-II (dois objetivos:
violação de SLO e custo) — um controlador hand-tuned "sem noção de custo"
tende a ficar nessa zona de equilíbrio arriscada, e é isso que a
otimização multiobjetivo vai poder corrigir.

### Como validei os domínios de `fila` e `tendencia` (Fase 1 revisitada)?

Rodei o ambiente com o controlador fuzzy padrão (500 passos, sem pico) e
observei: `fila` (por instância) fica em 0 na maior parte do tempo, com
p90 ≈ 11–15 e picos pontuais até ~45–70 — o domínio `[0, 50]` (Fase 1)
cobre bem a faixa normal e satura (sem quebrar) nos picos mais extremos,
o que é aceitável. `tendencia` fica tipicamente entre -2.3 e +2.3 (p10/p90)
no regime sem pico, mas **durante um pico de tráfego realista**
(`pico_amplitude=40`, 30 passos) chega a +9/+13 logo no início do pico —
exatamente a faixa que os conjuntos "subindo"/"caindo" (ponto de corte em
±8) precisam para disparar com força perto do pico, confirmando que os
limites de -8/0/8 (Fase 1) fazem sentido: ficam "quietos" (estável) na
operação normal e disparam justamente quando um pico real começa.

## Fase 4 — Baselines e métricas

### Como os baselines foram ajustados para uma comparação justa?

O limiar (`ControladorLimiar`) usa só CPU (40%/70%), no estilo
Kubernetes HPA clássico. O PID (`ControladorPID`) atua sobre o erro
`cpu - setpoint` (setpoint 65%) e teve a saída limitada a `[-3, 3]` — a
mesma faixa de atuação do fuzzy — porque sem esse limite os primeiros
testes mostraram o PID chegando a pedir `delta=±7` em um único passo (os
ganhos iniciais eram agressivos demais); limitei a saída e reduzi os
ganhos (`kp=0.025, ki=0.004, kd=0.015`) para que os três controladores
disputem na mesma faixa de atuação por passo, isolando a diferença real
entre as estratégias (não um PID descalibrado).

### O que a tabela comparativa mostrou (cenário com pico, mesma seed)?

Rodando os 3 controladores no mesmo cenário (pico de tráfego, mesma
seed): o **fuzzy** teve o menor custo (soma de instâncias ao longo do
tempo) mas também a única violação de SLO e a maior fila máxima; **limiar**
e **PID** tiveram zero violação de SLO, mas custaram mais (mantiveram mais
instâncias ligadas por precaução). Isso é o trade-off custo×SLO
esperado, e é exatamente o motivo da extensão futura com NSGA-II —
otimizar os parâmetros do fuzzy para reduzir a violação sem perder a
vantagem de custo. O PID também teve o maior número de mudanças de escala
(mais "oscilação"), coerente com sua sensibilidade a ruído via termo
derivativo.

## Perguntas prováveis na apresentação

**P: Por que não usar só um if/else com limiares de CPU, tipo Kubernetes HPA?**
R: É um dos baselines do projeto (`baselines.py`) justamente para comparar.
O problema do if/else é que ele oscila nas bordas dos limiares (ex.: CPU
oscilando entre 69% e 71% com limiar em 70% causa scale up/down repetido) e
não combina múltiplos sinais (fila, tendência) de forma gradual — o fuzzy
combina os 3 sinais com pertinência parcial, suavizando essas bordas.

**P: Por que não um PID simples?**
R: PID (outro baseline) controla bem uma única variável de erro (CPU vs.
setpoint), mas não tem como incorporar fila ou tendência de forma nativa
sem virar um PID multivariável mal-justificado. Fuzzy é a ferramenta
natural para combinar 3 variáveis com faixas difusas e nomes linguísticos.

**P: Como vocês garantem que não existe combinação de entradas sem regra ativa?**
R: A base de regras é gerada por um critério (soma dos níveis das 3
entradas), não escrita manualmente regra a regra, então as 27 combinações
têm cobertura garantida por construção. Isso é testado automaticamente
(`test_cobertura_grid_sem_nan_nem_excecao`): uma varredura fina do espaço
de entrada confere que a saída nunca é NaN nem lança exceção.

**P: Por que a fila é normalizada por instância?**
R: Porque fila absoluta depende de quantas instâncias já existem — 100
requisições atrás de 10 instâncias é bem diferente de atrás de 2. Dividir
pelo número de instâncias torna o critério de decisão independente da
escala atual do sistema.

**P: O que aconteceria se vocês trocassem o centroide por outro método de defuzzificação?**
R: O resultado mudaria de forma suave para pequenos ajustes de entrada
(centroide pondera todo o conjunto agregado), enquanto `mom` (média dos
máximos) ou `bisector` podem produzir saltos quando o conjunto dominante
muda — pior para estabilidade da malha de controle e para a futura
otimização via NSGA-II, que precisa de uma função objetivo bem comportada.

**P: Por que o aumento de instâncias é atrasado e a redução não?**
R: Representa o tempo real de provisionamento (boot de uma VM/container)
versus o desligamento, que é imediato. Esse atraso assimétrico é
justamente o que torna a malha fechada interessante: um controlador que
reage tarde a um pico paga em violação de SLO porque a capacidade extra
só chega alguns passos depois.

**P: Por que o sistema fica com CPU em 100% boa parte do tempo mesmo sem pico?**
R: É esperado dado o ruído Poisson nas chegadas (desvio padrão proporcional
à raiz da média) combinado com um controlador que não mantém margem de
segurança grande — ele reage à sobrecarga, não a evita com antecedência,
porque manter instâncias extras tem custo. Essa tensão custo×SLO é
documentada e é exatamente o que a extensão futura (NSGA-II, dois
objetivos) otimiza.

**P: Nos testes comparativos, o fuzzy teve violação de SLO e os baselines não — isso não é pior?**
R: É mais barato (menor custo, soma de instâncias ao longo do tempo) às
custas de alguma violação de SLO — um trade-off, não um erro. Limiar e
PID "erraram para o lado seguro" mantendo mais instâncias ligadas o tempo
todo. Esse trade-off explícito é o ponto de partida da extensão futura: o
NSGA-II otimiza os parâmetros do fuzzy exatamente nesses dois eixos
(violação de SLO vs. custo) em vez de eu ajustar os limiares à mão.

## Extensão — Workloads reais (NASA-HTTP e WorldCup98)

### Por que esses dois traces?

São os traces reais usados no artigo replicado (referências [25] e [26]) e
foram exigidos pela professora. Vêm do Internet Traffic Archive.
`scripts/baixar_traces.py` lê o link na própria página de cada dataset. As
páginas publicam URLs `ftp://`; o script usa o mesmo servidor e caminho por
HTTPS e descompacta cada `.gz` até o fim para conferir a integridade. Os
brutos ficam em `data/raw/` (fora do git).

### Qual arquivo do WorldCup98 e por quê?

**`wc_day78_2.gz`**: dia 78 = **12/07/1998, a final (Brasil × França)**,
parte 2 de 2 do dia. A página lista a data de cada número de dia. Um
arquivo guarda no máximo 7 milhões de requisições, então em dias
movimentados o dia é partido em vários. O requisito era usar um único
arquivo, e ele precisava cobrir 4 h contendo um jogo:

| Candidato | O que cobre (horário de Paris) | Veredito |
|---|---|---|
| `wc_day77_1` (disputa de 3º lugar) | 00:00–21:10; atinge os 7 milhões no começo do jogo (21:00) | descartado: janela final quase plana, termina durante o jogo |
| `wc_day78_1` (final, parte 1) | começa às 00:00; primeira parte do dia | descartado: o dia continua na parte 2, que contém o jogo (inspecionei só o trecho inicial, até 07:54) |
| **`wc_day78_2`** (final, parte 2) | 17:43–23:59, 6.583.358 requisições | **escolhido**: pré-jogo, jogo (21:00) e pós-jogo |

Os timestamps do arquivo são GMT; somo 2 h para o horário local, como a
página manda. Descarto o primeiro e o último minuto porque, num pedaço de
dia, eles podem estar incompletos.

### Como leio os arquivos? O que é "linha malformada"?

WC98: registros de 20 bytes big-endian, lidos de uma vez com
`np.frombuffer` e um `dtype` estruturado, sem compilar as ferramentas em C.
Se o tamanho não for múltiplo de 20, o código levanta erro (arquivo
truncado). NASA: uma linha é válida se tiver host, horário entre
colchetes, pedido entre aspas, status de 3 dígitos e bytes (ou `-`), com
data existente. Em julho/1995 foram **1.891.714 requisições válidas e 1
linha descartada**. Minutos sem requisição entram como zero.

### Qual janela de 4 horas, e por quê?

O artigo não informa dias nem janelas (a Fig. 4 só mostra ~4 h). Critério:
**240 minutos centrados no minuto de maior número de requisições** do
arquivo; se a janela passar da borda, é deslocada, mantendo 4 h. É um
critério reprodutível e que não depende de olhar o resultado do
controlador.

| | NASA | WorldCup98 |
|---|---|---|
| Janela (horário local) | 13/07/1995 07:49–11:48 | 12/07/1998 20:00–23:59 |
| Posição do pico | minuto 120 (centro) | minuto 175, 22:55 (a janela encostou no fim do dia) |
| Original (req/min): mín / média / máx | 6 / 190,1 / 405 | 10.342 / 21.622,7 / 41.955 |

A janela da NASA tem quedas bruscas de poucos minutos (até 6 req/min numa
janela com média de 190). Estão no log original; não sei a causa e não as
removi, para não editar o trace.

Limitação do critério: o "maior minuto" é sensível a um pico isolado.

### Como e por que escalei os traces?

O simulador atende no máximo `n_max × capacidade = 10 × 10 = 100`
requisições por passo. Escala **linear**, com um único fator por trace, para
o pico da janela valer **90 req/passo**: exige até 9 das 10 instâncias
(precisa escalar de verdade), com 10% de folga para existir capacidade que
atenda o pico. Fator linear preserva a forma da curva.

| | Fator | Escalada (req/passo): mín / média / máx |
|---|---|---|
| NASA | 0,22222222 (= 90/405) | 1,33 / 42,24 / 90 |
| WorldCup98 | 0,00214516 (= 90/41955) | 22,19 / 46,38 / 90 |

Consequência: os dois traces têm o mesmo pico depois da escala; o que os
diferencia é a **forma** (a NASA é ruidosa, o WorldCup é suave).

### `fila` e `tendencia` continuam dentro dos domínios fuzzy?

Medido com o fuzzy manual:

| | `tendencia` (domínio ±20) | `fila`/instância (domínio 0–50) |
|---|---|---|
| NASA | −11,80 a +12,18, nunca sai | máx 98,4; passa de 50 em 7 dos 240 passos (2,9%) |
| WorldCup98 | −3,87 a +5,52, nunca sai | máx 15,1, nunca sai |

Quando `fila` passa de 50, o controlador satura a entrada em 50 ("grande"
com pertinência 1), comportamento já aceito no modo sintético (Fase 2). A
faixa de `fila` vale para o controlador **manual**; com outros parâmetros a
fila pode crescer muito mais e saturar. Já a `tendencia` depende só do
trace. No WorldCup ela nunca passa de ±8, então os conjuntos
"caindo"/"subindo" **manuais** atuam pouco nesse trace.

## Extensão — Ambiente com trace

### Por que as chegadas não têm ruído?

No artigo, as chegadas são as requisições reais do trace. Somar Poisson
poria aleatoriedade em cima de uma variabilidade que o dado real já tem.
Por isso `chegadas(t)` é o valor escalado da série (pode ser fracionário;
o modelo de fila é de fluxo). Existe `ruido_serie=True` (Poisson com média
igual à série), **desligado por padrão**, caso se queira testar robustez;
não é usado em nenhum resultado. Consequência: nos traces a avaliação é
determinística, e a seed do NSGA-II só muda a **busca**.

### Por que o resto do ambiente não mudou?

`capacidade`, `n_min/n_max`, `n_inicial=3` e atraso de 3 passos (agora 3
minutos) são os mesmos do modo sintético. A única exceção é o limite de
SLO: **1,0 passo nos traces** (ver abaixo) e 2,0 no modo sintético.
`serie_chegadas=None` mantém o comportamento antigo; um teste de regressão
compara com métricas medidas antes da mudança. `passos=None` passou a
significar "tamanho da série" (ou 500 no modo sintético).

### Qual é a baseline (a "Tabela II")?

Fuzzy manual (`VETOR_PADRAO`), 240 passos, trace escalado sem ruído:

| Workload | Custo | Violação de SLO | Fila máxima | Mudanças de escala |
|---|---|---|---|---|
| NASA | 1214 | 17,92% (43 passos) | 234,4 | 95 |
| WorldCup98 | 1309 | 5,42% (13 passos) | 117,7 | 27 |

### Por que o limite de SLO é 1 minuto nos traces?

A primeira medição usou o limite do modo sintético, 2 passos (2 min). Com
ele o fuzzy manual **não violava nenhum passo no WorldCup**. Como
`RPD_slo` divide pela violação da baseline, ele ficava indefinido, assim
como a soma `RPD_custo + RPD_slo` (a "combinada" do artigo). Nenhuma
solução poderia melhorar o SLO nesse trace. A causa provável (hipótese) é a
curva suave combinada com um limite folgado.

**Decisão: 1,0 passo (1 min) nos dois traces; o modo sintético continua em
2,0.** É preciso dizer com clareza: **a escolha foi feita depois de ver a
sensibilidade da baseline** (tabela abaixo). Não há um critério técnico que
prefira 1,0 a 0,5; 1,0 é a menor mudança, entre os valores testados, que
produz violação no WorldCup. O fuzzy manual não usa o limite para decidir,
então comportamento e custo da baseline não mudam, só a contagem de
violações. O NSGA-II, que usa a violação como objetivo, pode achar soluções
diferentes. Ressalva no WorldCup: a base do RPD são só 13 passos, e um
passo a mais ou a menos muda o `RPD_slo` em cerca de 7,7 pontos. Por isso o
valor absoluto aparece sempre ao lado do RPD.

Sensibilidade da baseline (violação em % dos passos; o custo não depende do
limite):

| Pico da escala | Trace | limite 2,0 | 1,0 | 0,5 | 0,1 | Custo |
|---|---|---|---|---|---|---|
| 90 | NASA | 12,08 | 17,92 | 21,67 | 29,58 | 1214 |
| 95 | NASA | 12,92 | 17,50 | 22,92 | 39,58 | 1268 |
| 100 | NASA | 11,67 | 18,33 | 26,67 | 42,92 | 1299 |
| 90 | WC98 | 0,00 | 5,42 | 11,67 | 17,92 | 1309 |
| 95 | WC98 | 0,00 | 2,92 | 9,17 | 13,75 | 1387 |
| 100 | WC98 | 0,00 | 4,58 | 10,00 | 19,58 | 1466 |

O pico da escala continua em 90: mudar só a escala, até 100, não gerava
violação no WorldCup com o limite 2,0.

## Extensão — NSGA-II

### Como o problema foi formulado?

14 variáveis reais (o vetor de `params_to_controller`), com limites iguais
aos domínios: CPU [0, 100], fila [0, 50], tendência [−20, 20], saída
[−3, 3]. Dois objetivos a minimizar, `slo_violations` e `cost`, vindos de
`avaliar()`. As 27 regras não mudam.

### Por que usar `repair()` em vez de restrições?

Crossover e mutação geram vetores com os pontos fora de ordem (p.ex. o pico
de "baixa" acima do de "média"). A classe `RepairFuzzy` aplica `repair()`
(ordena, recorta ao domínio, separa pontos coincidentes) à população
inicial e aos filhos **antes** da avaliação, então o orçamento não é gasto
com indivíduos inválidos. O artigo faz diferente: descarta o inválido e o
substitui. Efeito colateral: o reparo por ordenação muda a distribuição da
busca (vetores sorteados fora de ordem são permutados).

Caso raro: um conjunto de saída pode ficar tão estreito que some na grade
de 201 pontos. Se só dispararem regras que apontam para ele, o skfuzzy não
consegue defuzzificar (`EmptyMembershipError`). Esse indivíduo recebe o
pior valor nos dois objetivos (100% de violação, custo 10 × 240). No piloto
atual: **1 caso em 1200 avaliações**.

Esse caso revelou um bug na primeira versão: o skfuzzy, por padrão
(`lenient=True`), **omite a saída sem avisar** e o programa quebrava com
`KeyError`; além disso, o código capturava a classe de exceção errada (a de
`skfuzzy.defuzzify`, não a de `skfuzzy.control`). O teste usava uma falha
simulada com a mesma classe errada e por isso passava. Correção:
`lenient=False` no controlador e a exceção certa; o teste agora usa o vetor
real que falhou. Os controladores que defuzzificam normalmente não são
afetados.

### Quais os parâmetros e quanto tempo leva?

| Parâmetro | Valor |
|---|---|
| População / gerações | 40 / 30 (1200 avaliações) |
| Crossover | SBX, probabilidade 0,9, η = 15 |
| Mutação | polinomial, η = 20, probabilidade 1/14 por variável |
| Seleção e sobrevivência | padrão NSGA-II do pymoo 0.6.2 |
| População inicial | uniforme aleatória nos limites + reparo (a baseline **não** é injetada) |
| Paralelismo | 16 processos |

Tempo medido (i9-13900HX, 24 núcleos / 32 threads, Windows, Python
3.14.5): **uma avaliação de 240 passos leva ~2,2 s em série** (a primeira
medição da sessão deu 3,8 s); o tempo é gasto na inferência passo a passo
do controlador. Em série, 1200 avaliações levariam cerca de 44 min. Com 16
processos, o tempo efetivo foi ~0,23 s por avaliação, e o **primeiro
piloto levou 281 s (4,7 min)**. Com 24 e 32 processos o ganho foi pequeno
(0,22 e 0,21 s). Isso cabia na faixa de ~5–10 min por trace, então mantive
40 × 30. Paralelizar não muda o resultado (há um teste comparando serial e
paralelo).

**Variação de tempo:** o segundo piloto (limite 1,0) levou **885 s (14,8
min)**. No mesmo período, uma avaliação isolada da baseline variou de 1,8 a
10,4 s. Na rodada final, a mesma seed 1 deu **uma frente idêntica** em 311
s. Como o cálculo foi o mesmo, a lentidão veio da máquina ou do ambiente, e
não da busca; a causa específica não foi identificada. Nas execuções
finais, cada uma levou de **305 a 311 s**, e as 10 terminaram em cerca de
51 min.

Preferi paralelizar a reescrever a inferência em numpy: o controlador
otimizado continua sendo exatamente o mesmo código da baseline.

### Como escolho as três soluções? Qual é a "combinada"?

- **Melhor em custo** e **melhor em SLO**: os extremos da frente (empate
  decidido pelo outro objetivo).
- **Combinada (ponto ideal)**: normalizo cada objetivo para [0, 1] pelo
  mínimo e máximo **da própria frente** e escolho o ponto com menor
  distância euclidiana até (0, 0). Não depende da baseline, então funciona
  também quando o RPD de SLO não é definido.
- **Combinada (critério do artigo)**: a seção V-B do artigo define a
  "combined best" como a solução com o **menor valor da soma `RPD_cost` +
  `RPD_slo`**, considerando os objetivos igualmente importantes (a Tabela
  III tem a coluna `RPD_cost+slo`). Calculo também esse (`combinada_rpd`),
  e as tabelas mostram os dois.

Os dois podem discordar bastante (ver o piloto). O ponto ideal é sensível
aos extremos da frente: uma solução degenerada de custo baixíssimo estica o
eixo do custo. No critério do artigo pesa mais o objetivo com maior
variação percentual (no piloto, o SLO, que vai de −100% a centenas de %).

### O que é o RPD?

`RPD = (otimizado − baseline) / baseline × 100` (equações 4 e 5 do artigo).
**Negativo = melhoria**, porque os dois objetivos são de minimizar. Com
baseline zero é indefinido (NaN, mostrado como "—").

### O que o piloto mostrou (NASA, seed 1)?

Com o limite de 1,0: 1200 avaliações em 885 s, 1 penalizada, frente final
com 40 soluções. Figura: `docs/pareto_nasa_seed1.png`.

| Solução | Custo | RPD custo | Violação de SLO | RPD SLO | Soma |
|---|---|---|---|---|---|
| Baseline manual | 1214 | — | 17,92% | — | — |
| Melhor em custo | 240 | −80,23% | 99,58% | +455,81% | +375,58 |
| Melhor em SLO | 1735 | +42,92% | 0,00% | −100,00% | −57,08 |
| Combinada (ponto ideal) | 1114 | −8,24% | 21,25% | +18,60% | +10,37 |
| Combinada (artigo) | 1290 | +6,26% | 2,50% | −86,05% | −79,79 |

Seis soluções da frente **dominam** a baseline (melhores nos dois
objetivos). Exemplos: custo 1205 com 7,92% de violação (−0,7% de custo e
−55,8% de violação) e custo 1162 com 16,25% (−4,3% e −9,3%). **Nenhuma das
soluções "de tabela" é uma delas:** a "melhor em custo" é degenerada (240 =
uma instância por passo na média, viola em quase todo passo); zerar a
violação custa 43% a mais; a do ponto ideal piora o SLO; e a do artigo
reduz muito a violação, mas custa 6% a mais. É **uma seed só**: valida o
pipeline, não é resultado final.

Para registro, o primeiro piloto (limite 2,0) teve outra frente: a melhor
em SLO chegava a 0% com custo 1235. Os dois pilotos não são comparáveis,
porque o objetivo de SLO mudou.

### O que as execuções finais mostraram (5 seeds por trace)?

Rodada de 01/12/2026, código do commit `3e80969`, i9-13900HX, Python
3.14.5 (versões em `docs/resultados/ambiente.txt`). Tabelas completas
(média ± desvio, melhor e pior) em `docs/resultados/tabelas.md`; frentes em
`docs/resultados/pareto_consolidado.png`. 12.000 avaliações, **3
penalizadas**.

| Trace (baseline) | Solução | Custo (média ± desvio) | RPD custo | Violação de SLO | RPD SLO |
|---|---|---|---|---|---|
| NASA (1214; 17,92%) | Combinada (artigo) | 1317 ± 59 | +8,50% | 2,50% ± 1,93 | −86,05% |
| | Combinada (ponto ideal) | 1103 ± 7 | −9,11% | 16,17% ± 4,19 | −9,77% |
| | Melhor em SLO | 1759 ± 104 | +44,86% | 0,00% | −100% |
| | Melhor em custo | 287 ± 106 | −76,34% | 99,58% | +455,81% |
| WC98 (1309; 5,42%) | Combinada (artigo) = melhor em SLO | 1222 ± 18 | −6,63% | 0,00% | −100% |
| | Combinada (ponto ideal) | 1141 ± 5 | −12,85% | 11,58% ± 1,36 | +113,85% |
| | Melhor em custo | 240 ± 0 | −81,67% | 99,58% | +1738,46% |

- **Nos dois traces, todas as seeds acharam soluções que dominam a
  baseline** (NASA: 4 a 8 por frente; WC98: 5 a 9).
- **Sem piorar o SLO**, o menor custo de cada seed ficou entre −4,3% e
  −10,0% na NASA e entre −10,2% e −11,4% no WC98.
- **WC98:** o resultado mais forte. Nas 5 seeds, a combinada do artigo
  zera a violação **e** reduz o custo.
- **NASA:** há uma troca. A combinada do artigo reduz muito a violação, mas
  custa mais que a baseline nas 5 seeds, ou seja, **não a domina**. Sem
  aumentar o custo, a menor violação de cada seed ficou entre 4,58% e
  9,58%.
- **Ponto ideal:** no WC98 piora o SLO nas 5 seeds; na NASA piora em 2 das
  5 (seeds 1 e 2).
- **Melhor em custo** é degenerada nos dois traces (viola em quase todo
  passo).

Ressalvas: são só 5 seeds; a otimização e a avaliação usam a mesma janela;
no WC98 a base do RPD de SLO tem só 13 passos; "melhor" e "pior" por métrica
podem vir de execuções diferentes.

### Perguntas prováveis na apresentação (extensão)

**P: Otimizar e avaliar no mesmo trace não é sobreajuste?**
R: É uma limitação. Os parâmetros são ajustados e medidos na mesma janela
de 4 h (o artigo também reporta o resultado do GA por cenário). Não posso
afirmar que as soluções generalizam para outro dia; testar a solução de um
trace no outro seria um próximo passo.

**P: Se a avaliação é determinística, para que 5 seeds?**
R: O NSGA-II é estocástico (população inicial, crossover, mutação). As
seeds medem a variabilidade do **algoritmo de busca**, não do ambiente.

**P: Por que não comparar os números com os do artigo?**
R: Simulador, arquitetura do controlador, métrica de SLO, unidade de custo
e escala são diferentes. Comparo o **método** e o sentido do resultado
(RPD contra a minha própria baseline).

## Divergências em relação ao artigo

Ullah, Li, Hussain e Shen (IEEE SSCI 2016).

### O ambiente é o mesmo?

Não. O artigo usa **CloudSim** (Java) com jFuzzyLogic e jMetal; aqui é um
**simulador próprio** em Python (fila de fluxo, passo de 1 minuto,
capacidade fixa de 10 por instância, atraso de provisionamento de 3
passos), com scikit-fuzzy e pymoo. Não há jobs individuais nem VMs
simuladas. O custo daqui é a soma de instâncias por passo
(instância·minuto); o do artigo é em "$", calculado pelo tempo de uso das
VMs. Valores absolutos não são comparáveis.

### A arquitetura do fuzzy é a mesma?

Não. No artigo o fuzzy é um **supervisor com 13 regras**: entradas
Workload, ResponseTime e ControlError; a saída escolhe entre não escalar ou
um de três controladores integrais (Lazy, Moderate, Aggressive, com ganhos
fixos), e o controlador escolhido calcula o número de VMs. No meu projeto o
fuzzy **decide diretamente o Δ de instâncias** (27 regras; entradas CPU,
fila/instância e tendência). Nos dois casos, a otimização não mexe nas
regras.

### O cromossomo é o mesmo?

Não. Artigo: **64 bits** em codificação binária, com 17 parâmetros de
pertinência mais o **operador de defuzzificação** (4 opções), faixas de
busca por parâmetro (Tabela I) e inválidos descartados e substituídos.
Aqui: **14 genes reais**, limites = domínio inteiro de cada variável,
inválidos reparados, **centroide fixo**. SBX e mutação polinomial são os
operadores usuais para codificação real.

### A métrica de SLO é equivalente?

Em intenção sim, em definição não. Artigo: cada requisição é um job com
tempo de serviço sorteado entre **10 e 500 ms**; há violação quando a
execução do job passa de **1 s**, e a métrica é o **número de violações**.
Aqui: há violação num passo quando a **espera estimada**
`q / (n × capacidade)` passa de **1 passo (1 min)** nos traces (2 passos no
modo sintético), e a métrica é a **fração de passos** em violação.

- **Equivalência:** nos dois, viola-se quando a demanda fica tempo demais
  sem ser atendida; em geral, mais capacidade na hora certa reduz violação
  e aumenta custo.
- **Diferenças:** (1) a unidade é o minuto, não o job; (2) um passo com 90
  requisições pesa o mesmo que um com 2; (3) o limite é muito mais folgado
  (1 min contra 1 s); (4) não há tempo de serviço aleatório; (5) a
  granularidade é grossa: com 240 passos, o menor degrau é 0,42%. Usar
  contagem ou fração não afeta o RPD numa mesma janela; a falta de
  ponderação por requisição afeta.

### O NSGA-II é o mesmo?

Não. O artigo acrescenta ao NSGA-II **tamanho de população adaptativo**
(cresce 10% ou 15% e encolhe 5%) e **probabilidade de crossover
adaptativa** (método de Srinivas e Patnaik). Aqui é o **NSGA-II padrão** do
pymoo, com população e probabilidades fixas. Não encontrei no artigo o
tamanho inicial da população, o número de gerações, o critério de parada nem
o número de execuções; usei 40 × 30 (orçamento de tempo) e 5 seeds.

### Os traces são os mesmos?

As fontes são as mesmas, mas o artigo **não informa dias, janelas,
agregação nem escala**. Critérios meus: log de julho (NASA) e um arquivo do
dia da final (WC98), requisições por minuto, janela de 4 h no maior pico,
escala linear para pico de 90.

Um ponto que **não consigo reproduzir**: a Fig. 4(b) mostra a NASA entre
cerca de **15 e 40 mil requisições por minuto**. No log público de
julho/1995, o maior minuto tem **405** requisições. E 15 mil por minuto
durante 4 h dariam 3,6 milhões de requisições, mais que o mês inteiro (1,89
milhão). Logo, a figura do artigo não mostra a contagem bruta desse log
para esse eixo; pode haver uma transformação não descrita (hipótese). A
minha `docs/fig4_workloads.png` usa os **valores originais**, então o
painel da NASA vai até ~0,4 (×1000). No WorldCup a ordem de grandeza é
compatível (pico meu: 42 mil; figura do artigo: perto de 60 mil), mas a
forma da curva é diferente.

### E o workload "Dualphase"?

O artigo não publica a fonte (na Tabela II aparece "DualAuck"). **Fica de
fora**; é uma limitação desta replicação.
