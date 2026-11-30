@echo off
REM Opens the matching dashboard in your browser (Windows).
REM Installs Streamlit once if it is missing. Close this window to stop.
cd /d "%~dp0"
python -c "import streamlit" 2>nul || python -m pip install --user -r requirements.txt
python -m streamlit run app.py
pause
