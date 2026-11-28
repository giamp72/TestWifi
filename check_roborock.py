#!/usr/bin/env python3
"""Cerca Roborock/Xiaomi nella tabella ARP (usa i prefissi MAC di scan_wifi.py)."""
import sys
import scan_wifi
sys.stdout.reconfigure(errors="replace")  # emoji su console/pipe non UTF-8 (Windows)

arp = scan_wifi.read_arp_table()
print(f"Voci ARP: {len(arp)}\n")

found = [(ip, mac) for ip, mac in arp.items() if scan_wifi.is_roborock_mac(mac)]
for ip, mac in found:
    print(f"🤖 {scan_wifi.detect_device_type(mac)}: {ip} -> {mac}")

if not found:
    print("Nessun Roborock/Xiaomi nella tabella ARP (prova prima una scansione).\n")
    print("Tutti i dispositivi ARP:")
    for ip, mac in sorted(arp.items(), key=lambda kv: scan_wifi.ipaddress.IPv4Address(kv[0])):
        print(f"  {ip} -> {mac}")
