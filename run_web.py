#!/usr/bin/env python3
"""Avvio rapido dell'interfaccia web (stesse opzioni di web_app.py)."""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

if __name__ == "__main__":
    import web_app
    try:
        web_app.main()
    except KeyboardInterrupt:
        print("\n👋 Server fermato")
