@echo off
chcp 65001 >nul
rem muzik_ekle klasorundeki tum sarkilari botun muzik listesine yukler.
cd /d "%~dp0"
"C:\Users\fb_20\AppData\Local\Programs\Python\Python311\python.exe" toplu_muzik_yukle.py
pause
