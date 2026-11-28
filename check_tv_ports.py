#!/usr/bin/env python3
"""Controlla le porte aperte sulla TV LG. Uso: python check_tv_ports.py [IP]"""
import socket
import sys

ip = sys.argv[1] if len(sys.argv) > 1 else "192.168.1.3"
ports = {
    3000: "webOS SSAP (ws://, firmware meno recenti)",
    3001: "webOS SSAP (wss://, firmware recenti)",
    1900: "UPnP (di solito UDP, qui solo test TCP)",
    8080: "HTTP alternativo",
    80: "HTTP",
    443: "HTTPS",
}

print(f"Scansione porte su {ip}...\n")
for port, desc in ports.items():
    with socket.socket() as s:
        s.settimeout(1)
        status = "APERTA" if s.connect_ex((ip, port)) == 0 else "chiusa"
    print(f"  Porta {port:5d} ({desc}): {status}")
