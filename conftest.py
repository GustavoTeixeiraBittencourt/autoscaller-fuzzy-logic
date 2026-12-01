import os
import sys

# testes são headless: sem isso o matplotlib tenta abrir o Tk, que falha em
# instalações do Python com Tcl/Tk quebrado ou ausente
os.environ.setdefault("MPLBACKEND", "Agg")

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "src"))
