@echo off
cd /d "%~dp0"
if not exist .venv\Scripts\python.exe (
    py -m venv .venv
    if errorlevel 1 exit /b 1
)
.venv\Scripts\python.exe -c "import streamlit, pypdf, openai; from google import genai" >nul 2>&1
if errorlevel 1 (
    .venv\Scripts\python.exe -m pip install -r requirements.txt
    if errorlevel 1 exit /b 1
)
.venv\Scripts\python.exe -m streamlit run app.py
