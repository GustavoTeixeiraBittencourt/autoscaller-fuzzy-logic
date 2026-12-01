"""Baixa os traces reais do Internet Traffic Archive para data/raw/.

Uso (a partir da raiz do projeto):
    python scripts/baixar_traces.py

Os links são lidos das próprias páginas dos datasets. Elas publicam URLs
``ftp://``; o mesmo servidor entrega os mesmos arquivos por HTTPS, que é o
que usamos. O download é retomado de onde parou se a conexão cair (o
servidor é lento), e cada .gz é descompactado até o fim para conferir a
integridade.
"""
from __future__ import annotations

import gzip
import re
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

from workloads import ARQUIVO_NASA, ARQUIVO_WC98, DIR_RAW

PAGINAS = {
    ARQUIVO_NASA: "https://ita.ee.lbl.gov/html/contrib/NASA-HTTP.html",
    ARQUIVO_WC98: "https://ita.ee.lbl.gov/html/contrib/WorldCup.html",
}
TENTATIVAS = 20
TIMEOUT_S = 60
BLOCO = 1 << 16


def _abrir(url: str, cabecalhos=None):
    pedido = urllib.request.Request(url, headers={"User-Agent": "trace-downloader", **(cabecalhos or {})})
    return urllib.request.urlopen(pedido, timeout=TIMEOUT_S)


def link_na_pagina(url_pagina: str, nome_arquivo: str) -> str:
    for tentativa in range(1, TENTATIVAS + 1):
        try:
            with _abrir(url_pagina) as resposta:
                html = resposta.read().decode("latin-1")
            break
        except OSError as erro:
            if tentativa == TENTATIVAS:
                raise
            print(f"  página {url_pagina}: tentativa {tentativa} falhou ({erro})")
            time.sleep(3)
    achado = re.search(rf'href="((?:ftp|https?)://[^"]*/{re.escape(nome_arquivo)})"', html, flags=re.IGNORECASE)
    if achado is None:
        raise RuntimeError(f"link para {nome_arquivo} não encontrado em {url_pagina}")
    return re.sub(r"^(ftp|http)://", "https://", achado.group(1))


def baixar(url: str, destino: Path) -> None:
    parcial = destino.with_name(destino.name + ".part")
    for tentativa in range(1, TENTATIVAS + 1):
        ja_baixado = parcial.stat().st_size if parcial.exists() else 0
        try:
            cabecalhos = {"Range": f"bytes={ja_baixado}-"} if ja_baixado else {}
            with _abrir(url, cabecalhos) as resposta:
                retomando = resposta.status == 206
                restante = int(resposta.headers["Content-Length"])
                total = restante + (ja_baixado if retomando else 0)
                with open(parcial, "ab" if retomando else "wb") as saida:
                    while bloco := resposta.read(BLOCO):
                        saida.write(bloco)
            if parcial.stat().st_size == total:
                parcial.replace(destino)
                return
        except urllib.error.HTTPError as erro:
            if erro.code != 416:  # 416 = o .part já passou do tamanho: recomeça
                raise
            parcial.unlink()
        except OSError as erro:
            print(f"  tentativa {tentativa} falhou ({erro}); retomando...")
        time.sleep(3)
    raise RuntimeError(f"não consegui baixar {url} em {TENTATIVAS} tentativas")


def conferir_gzip(caminho: Path) -> int:
    """Descompacta até o fim (valida o CRC) e devolve o tamanho original."""
    tamanho = 0
    with gzip.open(caminho, "rb") as arquivo:
        while bloco := arquivo.read(1 << 20):
            tamanho += len(bloco)
    return tamanho


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    DIR_RAW.mkdir(parents=True, exist_ok=True)
    for nome, pagina in PAGINAS.items():
        destino = DIR_RAW / nome
        if destino.exists():
            print(f"{nome}: já existe, pulando o download")
        else:
            url = link_na_pagina(pagina, nome)
            print(f"{nome}: baixando de {url}")
            baixar(url, destino)
        print(f"{nome}: {destino.stat().st_size} bytes comprimidos, {conferir_gzip(destino)} descompactados (gzip OK)")


if __name__ == "__main__":
    main()
