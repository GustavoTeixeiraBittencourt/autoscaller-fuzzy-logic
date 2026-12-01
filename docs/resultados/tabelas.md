## Fuzzy manual (equivalente à Tabela II do artigo)

| Workload | Custo | SLO (% passos) | Fila máxima | Mudanças de escala |
| --- | --- | --- | --- | --- |
| Nasa | 1214 | 17.92 | 234.4 | 95 |
| Worldcup | 1309 | 5.42 | 117.7 | 27 |

## Média ± desvio padrão

| Workload | Solução | n | Custo | RPD custo (%) | SLO (% passos) | RPD SLO (%) | RPD custo+SLO |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Nasa | Melhor em custo | 5 | 287.20 ± 105.54 | -76.34 ± 8.69 | 99.58 ± 0.00 | 455.81 ± 0.00 | 379.47 ± 8.69 |
| Nasa | Melhor em SLO | 5 | 1758.60 ± 104.05 | 44.86 ± 8.57 | 0.00 ± 0.00 | -100.00 ± 0.00 | -55.14 ± 8.57 |
| Nasa | Combinada (ponto ideal) | 5 | 1103.40 ± 7.37 | -9.11 ± 0.61 | 16.17 ± 4.19 | -9.77 ± 23.39 | -18.88 ± 23.81 |
| Nasa | Combinada (menor soma de RPD, critério do artigo) | 5 | 1317.20 ± 59.20 | 8.50 ± 4.88 | 2.50 ± 1.93 | -86.05 ± 10.78 | -77.55 ± 7.56 |
| Worldcup | Melhor em custo | 5 | 240.00 ± 0.00 | -81.67 ± 0.00 | 99.58 ± 0.00 | 1738.46 ± 0.00 | 1656.80 ± 0.00 |
| Worldcup | Melhor em SLO | 5 | 1222.20 ± 18.43 | -6.63 ± 1.41 | 0.00 ± 0.00 | -100.00 ± 0.00 | -106.63 ± 1.41 |
| Worldcup | Combinada (ponto ideal) | 5 | 1140.80 ± 4.55 | -12.85 ± 0.35 | 11.58 ± 1.36 | 113.85 ± 25.16 | 101.00 ± 25.05 |
| Worldcup | Combinada (menor soma de RPD, critério do artigo) | 5 | 1222.20 ± 18.43 | -6.63 ± 1.41 | 0.00 ± 0.00 | -100.00 ± 0.00 | -106.63 ± 1.41 |

## Melhor execução (por métrica)

| Workload | Solução | n | Custo | RPD custo (%) | SLO (% passos) | RPD SLO (%) | RPD custo+SLO |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Nasa | Melhor em custo | 5 | 240.00 | -80.23 | 99.58 | 455.81 | 375.58 |
| Nasa | Melhor em SLO | 5 | 1645.00 | 35.50 | 0.00 | -100.00 | -64.50 |
| Nasa | Combinada (ponto ideal) | 5 | 1095.00 | -9.80 | 10.42 | -41.86 | -51.66 |
| Nasa | Combinada (menor soma de RPD, critério do artigo) | 5 | 1248.00 | 2.80 | 0.42 | -97.67 | -85.90 |
| Worldcup | Melhor em custo | 5 | 240.00 | -81.67 | 99.58 | 1738.46 | 1656.80 |
| Worldcup | Melhor em SLO | 5 | 1197.00 | -8.56 | 0.00 | -100.00 | -108.56 |
| Worldcup | Combinada (ponto ideal) | 5 | 1136.00 | -13.22 | 10.42 | 92.31 | 79.86 |
| Worldcup | Combinada (menor soma de RPD, critério do artigo) | 5 | 1197.00 | -8.56 | 0.00 | -100.00 | -108.56 |

## Pior execução (por métrica)

| Workload | Solução | n | Custo | RPD custo (%) | SLO (% passos) | RPD SLO (%) | RPD custo+SLO |
| --- | --- | --- | --- | --- | --- | --- | --- |
| Nasa | Melhor em custo | 5 | 476.00 | -60.79 | 99.58 | 455.81 | 395.02 |
| Nasa | Melhor em SLO | 5 | 1906.00 | 57.00 | 0.00 | -100.00 | -43.00 |
| Nasa | Combinada (ponto ideal) | 5 | 1114.00 | -8.24 | 21.25 | 18.60 | 10.37 |
| Nasa | Combinada (menor soma de RPD, critério do artigo) | 5 | 1397.00 | 15.07 | 5.00 | -72.09 | -65.50 |
| Worldcup | Melhor em custo | 5 | 240.00 | -81.67 | 99.58 | 1738.46 | 1656.80 |
| Worldcup | Melhor em SLO | 5 | 1244.00 | -4.97 | 0.00 | -100.00 | -104.97 |
| Worldcup | Combinada (ponto ideal) | 5 | 1146.00 | -12.45 | 13.75 | 153.85 | 140.71 |
| Worldcup | Combinada (menor soma de RPD, critério do artigo) | 5 | 1244.00 | -4.97 | 0.00 | -100.00 | -104.97 |

RPD = (NSGA-II − manual) / manual × 100; negativo = melhoria. Em cada métrica, melhor = mínimo e pior = máximo entre as seeds (podem vir de execuções diferentes).
