"""Test specifico per Roborock S6 MaxV e LG"""
import sys
import scan_wifi
sys.stdout.reconfigure(errors="replace")  # emoji su console/pipe non UTF-8 (Windows)

# Simula un Roborock S6 MaxV (prefisso d0:52:a8)
test_macs = {
    "d0:52:a8:12:34:56": "Roborock S6 MaxV (simulato)",
    "34:ce:00:aa:bb:cc": "Roborock S7 MaxV (simulato)",
    "b4:4b:d6:11:22:33": "Roborock S5 (simulato)",
    "c0:49:ef:de:ad:be": "LG TV (reale dalla rete)",
    "20:28:bc:b4:fc:b4": "LG TV (nuovo OUI 20:28:bc)",
    "00:1a:79:11:22:33": "LG TV (simulato)",
    "3c:47:11:aa:bb:cc": "Xiaomi generico (simulato)",
}

print("Test rilevamento dispositivi:")
print("=" * 60)
for mac, desc in test_macs.items():
    is_rb = scan_wifi.is_roborock_mac(mac)
    is_lg = scan_wifi.is_lg_mac(mac)
    dtype = scan_wifi.detect_device_type(mac)
    print(f"MAC: {mac}")
    print(f"  Descrizione: {desc}")
    print(f"  Roborock: {is_rb} | LG: {is_lg} | Tipo: {dtype}")
    print()

# Test con ARP reale
print("=" * 60)
print("Dispositivi reali in rete (da ARP):")
arp = scan_wifi.read_arp_table()
for ip, mac in arp.items():
    is_rb = scan_wifi.is_roborock_mac(mac)
    is_lg = scan_wifi.is_lg_mac(mac)
    dtype = scan_wifi.detect_device_type(mac)
    if is_rb or is_lg:
        print(f"  🎯 {ip} -> {mac} | Roborock: {is_rb} | LG: {is_lg} | {dtype}")
    else:
        print(f"     {ip} -> {mac}")