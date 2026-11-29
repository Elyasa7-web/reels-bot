@echo off
rem Günlük çalıştırma: her çağrıda 1 video üretir (Görev Zamanlayıcı günde 2 kez çağırır).
rem Ayrıntılı log: bot.log  |  Python hataları: run_output.log
cd /d "%~dp0"
"C:\Users\fb_20\AppData\Local\Programs\Python\Python311\python.exe" make_reel.py --count 1 >> "%~dp0run_output.log" 2>&1
