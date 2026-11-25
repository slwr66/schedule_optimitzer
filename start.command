#!/bin/bash
cd "$(dirname "$0")" || exit 1
exec .venv/bin/python -m streamlit run app.py --server.address 127.0.0.1 --server.headless false
