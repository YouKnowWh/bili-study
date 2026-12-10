@echo off
setlocal
set "ROOT=%~dp0"
if not defined BILI_WHISPER_CLI set "BILI_WHISPER_CLI=%ROOT%..\transcription-tools\whisper-cpp\whisper-cli.exe"
if not defined BILI_WHISPER_MODEL set "BILI_WHISPER_MODEL=%ROOT%..\transcription-tools\ggml-small-q5_1.bin"
"%ROOT%.venv\Scripts\python.exe" "%ROOT%register_global.py" --model "%BILI_WHISPER_MODEL%" --whisper "%BILI_WHISPER_CLI%"
if errorlevel 1 pause
