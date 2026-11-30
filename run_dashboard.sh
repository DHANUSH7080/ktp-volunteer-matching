#!/bin/sh
# Opens the matching dashboard in your browser (macOS / Linux).
# Installs Streamlit once if it is missing. Press Ctrl+C to stop.
cd "$(dirname "$0")"
python3 -c "import streamlit" 2>/dev/null || python3 -m pip install --user -r requirements.txt
python3 -m streamlit run app.py
