@echo off
cd /d C:\university\autoscaller-fuzzy-logic
set PYTHONIOENCODING=utf-8
.venv\Scripts\python.exe -u scripts\rodar_experimentos.py --traces nasa --saida outputs\final\nasa > outputs\final\nasa.log 2>&1
echo nasa %errorlevel% %date% %time% >> outputs\final\status.txt
.venv\Scripts\python.exe -u scripts\rodar_experimentos.py --traces wc98 --saida outputs\final\wc98 > outputs\final\wc98.log 2>&1
echo wc98 %errorlevel% %date% %time% >> outputs\final\status.txt
echo fim >> outputs\final\status.txt
