#!/usr/bin/env python3
"""Diagnosi connessione TV LG webOS. Uso: python debug_tv.py [IP]"""
import socket
import sys
sys.stdout.reconfigure(errors="replace")  # emoji su console/pipe non UTF-8 (Windows)

from lg_tv_control import LGWebOSClient, load_client_key

TV_IP = sys.argv[1] if len(sys.argv) > 1 else "192.168.1.3"

print(f"=== DIAGNOSI TV LG ({TV_IP}) ===")

print("\n1. Porte webOS:")
for port in (3000, 3001):
    with socket.socket() as s:
        s.settimeout(2)
        aperta = s.connect_ex((TV_IP, port)) == 0
    print(f"   Porta {port}: {'🟢 APERTA' if aperta else '🔴 CHIUSA'}")

print(f"\n2. Client key salvata: {'sì' if load_client_key(TV_IP) else 'no (servirà accettare sulla TV)'}")

print("\n3. Collegamento SSAP (se compare la richiesta sulla TV, accettala):")
try:
    tv = LGWebOSClient(TV_IP)
    tv.connect()
    print("   🟢 Collegato e autorizzato")
    print(f"   Volume: {tv.get_volume()}")
    tv.close()
except ImportError:
    print("   🔴 Libreria mancante: pip install websocket-client")
except Exception as e:
    print(f"   🔴 {e}")

print("\n=== FINE DIAGNOSI ===")
