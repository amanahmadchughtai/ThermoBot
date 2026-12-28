@echo off
cd /d "%~dp0"
echo === ThermoBot LLM setup ===
copy /y "%USERPROFILE%\Downloads\thermobot (1).gguf" thermobot.gguf
copy /y "%USERPROFILE%\Downloads\Modelfile" Modelfile
where ollama >nul 2>nul || winget install -e --id Ollama.Ollama --accept-source-agreements --accept-package-agreements
set "PATH=%PATH%;%LOCALAPPDATA%\Programs\Ollama"
timeout /t 10 /nobreak >nul
ollama create thermobot -f Modelfile
py -3.12 -m pip install numpy
echo === TEST ===
ollama run thermobot "Temperature is 25 C, is it normal?"
echo === DONE ===
pause
