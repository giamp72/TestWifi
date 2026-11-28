#!/usr/bin/env python3
"""
scan_wifi.py - Elenca i dispositivi presenti nella rete locale (Wi-Fi o cavo).

Funziona su Windows, macOS e Linux usando solo la libreria standard di Python
(3.8+). Non serve installare nulla e non servono permessi di amministratore.

Come funziona:
  1. Rileva l'IP del computer e la sottorete (es. 192.168.1.0/24).
  2. Invia un ping a ogni indirizzo della sottorete, in parallelo. Lo scopo e'
     soprattutto costringere il sistema operativo a risolvere l'indirizzo MAC
     (ARP): anche un dispositivo che blocca il ping di solito risponde all'ARP.
  3. Legge la tabella ARP del sistema e tiene gli indirizzi della sottorete.
  4. Prova a ricavare il nome (DNS inverso) e, se fornito un file OUI IEEE,
     il produttore della scheda di rete.

Usalo SOLO su reti di tua proprieta' o per cui hai l'autorizzazione.
"""

from __future__ import annotations

import argparse
import csv
import ipaddress
import platform
import re
import socket
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path

SYSTEM = platform.system()  # "Windows", "Darwin" (macOS), "Linux"
MAX_HOSTS_DEFAULT = 1024

MAC_RE = re.compile(r"([0-9a-fA-F]{1,2}[:-]){5}[0-9a-fA-F]{1,2}")
IP_RE = re.compile(r"\b(\d{1,3}(?:\.\d{1,3}){3})\b")


# Prefissi MAC (OUI) noti per Roborock / Xiaomi
# Fonte: IEEE OUI database + dispositivi noti
ROBOROCK_OUIS = {
    "34:ce:00",  # Roborock (S7, S7 MaxV, Q7, Q8, S6 MaxV)
    "28:6c:07",  # Roborock
    "d0:52:a8",  # Roborock (S6, S6 MaxV, S5 Max)  <-- S6 MaxV
    "b4:4b:d6",  # Roborock (S5)
    "f4:5c:89",  # Roborock
    "8c:85:90",  # Roborock
    "50:6b:8d",  # Xiaomi (include Roborock)
    "3c:47:11",  # Xiaomi
    "64:09:80",  # Xiaomi
    "64:90:c1",  # Roborock S6 MaxV (nuovo lotto)  <-- AGGIUNTO
    "88:0d:43",  # Xiaomi
    "a4:56:02",  # Xiaomi
    "ac:37:43",  # Xiaomi
    "28:c2:dd",  # Xiaomi / Roborock
    "34:80:b3",  # Xiaomi
    "68:3e:34",  # Xiaomi
    "9c:99:a0",  # Xiaomi
    "b0:d5:9d",  # Xiaomi
    "dc:4f:22",  # Xiaomi
    "e0:76:d0",  # Xiaomi
    "f8:0f:41",  # Xiaomi
}

# Prefissi MAC (OUI) noti per LG Electronics
LG_OUIS = {
    "00:1a:79",  # LG Electronics
    "00:1d:6a",  # LG Electronics
    "00:24:8c",  # LG Electronics
    "00:e0:64",  # LG Electronics
    "10:6f:3f",  # LG Electronics
    "20:28:bc",  # LG Electronics (nuovo - TV 20:28:bc:b4:fc:b4)
    "30:46:9a",  # LG Electronics
    "3c:cd:93",  # LG Electronics
    "40:16:3b",  # LG Electronics
    "44:03:2c",  # LG Electronics
    "48:5d:36",  # LG Electronics
    "54:4e:90",  # LG Electronics
    "58:56:3c",  # LG Electronics
    "5c:8d:4e",  # LG Electronics
    "60:01:94",  # LG Electronics
    "64:a6:51",  # LG Electronics
    "70:0b:7c",  # LG Electronics
    "74:d0:2b",  # LG Electronics
    "78:44:76",  # LG Electronics
    "7c:7a:91",  # LG Electronics
    "80:2a:a8",  # LG Electronics
    "84:3a:4b",  # LG Electronics
    "90:4c:e5",  # LG Electronics
    "94:65:9c",  # LG Electronics
    "98:d3:31",  # LG Electronics
    "a0:8c:fd",  # LG Electronics
    "bc:5f:f4",  # LG Electronics
    "c0:49:ef",  # LG Electronics
    "c4:41:1e",  # LG Electronics
    "c8:7b:23",  # LG Electronics
    "cc:46:d6",  # LG Electronics
    "d4:3d:7e",  # LG Electronics
    "d8:4f:37",  # LG Electronics
    "e4:3e:d7",  # LG Electronics
    "e8:4e:84",  # LG Electronics
    "ec:4f:82",  # LG Electronics
    "f0:18:98",  # LG Electronics
}


def is_roborock_mac(mac: str) -> bool:
    """Verifica se il MAC appartiene a un dispositivo Roborock/Xiaomi noto."""
    if not mac:
        return False
    mac_prefix = mac[:8].lower()
    return mac_prefix in ROBOROCK_OUIS


def is_lg_mac(mac: str) -> bool:
    """Verifica se il MAC appartiene a un dispositivo LG Electronics noto."""
    if not mac:
        return False
    mac_prefix = mac[:8].lower()
    return mac_prefix in LG_OUIS


def detect_device_type(mac: str) -> str:
    """Rileva il tipo di dispositivo basato sul prefisso MAC."""
    if not mac:
        return ""
    mac_prefix = mac[:8].lower()
    if mac_prefix in ROBOROCK_OUIS:
        # Identifica modelli specifici Roborock
        if mac_prefix in ("d0:52:a8", "64:90:c1"):
            return "Roborock S6 MaxV"
        elif mac_prefix == "34:ce:00":
            return "Roborock S7/S7 MaxV/Q7/Q8"
        elif mac_prefix == "b4:4b:d6":
            return "Roborock S5"
        elif mac_prefix == "8c:85:90":
            return "Roborock (recenti)"
        elif mac_prefix in ("50:6b:8d", "3c:47:11", "64:09:80", "88:0d:43",
                            "a4:56:02", "ac:37:43", "28:c2:dd", "34:80:b3",
                            "68:3e:34", "9c:99:a0", "b0:d5:9d", "dc:4f:22",
                            "e0:76:d0", "f8:0f:41"):
            return "Xiaomi / Roborock"
        return "Roborock/Xiaomi"
    elif mac_prefix in LG_OUIS:
        return "LG Electronics"
    return ""


@dataclass
class Device:
    ip: str
    mac: str = ""
    hostname: str = ""
    vendor: str = ""
    ping: bool = False
    notes: list[str] = field(default_factory=list)
    is_roborock: bool = False
    is_lg: bool = False
    device_type: str = ""


# ---------------------------------------------------------------------------
# Rilevamento della rete
# ---------------------------------------------------------------------------

def local_ip() -> str:
    """IP locale usato per uscire verso Internet.

    Il 'connect' su un socket UDP non invia pacchetti: serve solo a far
    scegliere al sistema l'interfaccia e l'indirizzo di uscita.
    """
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("192.0.2.1", 9))  # indirizzo di documentazione, mai contattato
        return s.getsockname()[0]
    finally:
        s.close()


def _run(cmd: list[str], timeout: float = 10) -> str:
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return ""
    # Su Windows l'output e' nella codepage della console: decodifica tollerante.
    return out.stdout.decode(errors="replace")


def detect_prefix(ip: str) -> int | None:
    """Cerca la lunghezza del prefisso (es. 24) dell'interfaccia con questo IP."""
    if SYSTEM == "Linux":
        out = _run(["ip", "-o", "-f", "inet", "addr", "show"])
        m = re.search(rf"inet {re.escape(ip)}/(\d+)", out)
        if m:
            return int(m.group(1))
        out = _run(["ifconfig"])
    elif SYSTEM == "Darwin":
        out = _run(["ifconfig"])
    elif SYSTEM == "Windows":
        out = _run(["ipconfig"])
        # Blocco dell'interfaccia: riga con l'IP seguita dalla riga della subnet mask.
        lines = out.splitlines()
        for i, line in enumerate(lines):
            if re.search(rf"(?<![\d.]){re.escape(ip)}(?![\d.])", line):
                for nxt in lines[i + 1:i + 4]:
                    m = re.search(r"(255\.\d+\.\d+\.\d+)", nxt)
                    if m:
                        return ipaddress.IPv4Network(f"0.0.0.0/{m.group(1)}").prefixlen
        return None
    else:
        return None

    # ifconfig: "inet 192.168.1.10 netmask 0xffffff00" (macOS)
    #       o   "inet 192.168.1.10  netmask 255.255.255.0" (Linux vecchio)
    m = re.search(rf"inet (?:addr:)?{re.escape(ip)}\s+(?:netmask|Mask:)\s*(\S+)", out)
    if m:
        mask = m.group(1)
        if mask.startswith("0x"):
            mask = str(ipaddress.IPv4Address(int(mask, 16)))
        return ipaddress.IPv4Network(f"0.0.0.0/{mask}").prefixlen
    return None


# ---------------------------------------------------------------------------
# Ping sweep
# ---------------------------------------------------------------------------

def ping_cmd(ip: str, timeout_ms: int) -> list[str]:
    if SYSTEM == "Windows":
        return ["ping", "-n", "1", "-w", str(timeout_ms), ip]
    if SYSTEM == "Darwin":
        return ["ping", "-c", "1", "-W", str(timeout_ms), ip]  # macOS: millisecondi
    return ["ping", "-c", "1", "-W", str(max(1, timeout_ms // 1000)), ip]  # Linux: secondi


def ping(ip: str, timeout_ms: int) -> bool:
    try:
        r = subprocess.run(
            ping_cmd(ip, timeout_ms),
            capture_output=True,
            timeout=timeout_ms / 1000 + 3,
        )
    except (OSError, subprocess.TimeoutExpired):
        return False
    if r.returncode != 0:
        return False
    # Su Windows "Host di destinazione non raggiungibile" puo' restituire 0:
    # consideriamo valida solo una risposta con TTL.
    return b"TTL=" in r.stdout.upper()


# ---------------------------------------------------------------------------
# Tabella ARP
# ---------------------------------------------------------------------------

def normalize_mac(mac: str) -> str:
    parts = re.split(r"[:-]", mac)
    return ":".join(p.zfill(2) for p in parts).lower()


def parse_arp_text(text: str) -> dict[str, str]:
    """Estrae coppie IP -> MAC dall'output di 'arp -a', 'arp -an' o 'ip neigh'.

    Formati gestiti:
      Windows: "  192.168.1.1     aa-bb-cc-dd-ee-ff     dinamico"
      macOS:   "? (192.168.1.1) at aa:bb:cc:dd:ee:ff on en0 ifscope [ethernet]"
               (macOS omette gli zeri iniziali: "a:b:c:d:e:f")
      Linux:   "192.168.1.1 dev wlan0 lladdr aa:bb:cc:dd:ee:ff REACHABLE"
    """
    table: dict[str, str] = {}
    for line in text.splitlines():
        ip_m = IP_RE.search(line)
        mac_m = MAC_RE.search(line)
        if not ip_m or not mac_m:
            continue
        if re.search(r"incomplete|FAILED", line, re.IGNORECASE):
            continue
        table[ip_m.group(1)] = normalize_mac(mac_m.group(0))
    return table


def read_arp_table() -> dict[str, str]:
    if SYSTEM == "Linux":
        table = {}
        try:
            with open("/proc/net/arp") as f:
                next(f)
                for line in f:
                    cols = line.split()
                    # Flags 0x0 = voce incompleta
                    if len(cols) >= 4 and cols[2] != "0x0":
                        table[cols[0]] = normalize_mac(cols[3])
        except OSError:
            pass
        if table:
            return table
        return parse_arp_text(_run(["ip", "neigh"]) or _run(["arp", "-an"]))
    if SYSTEM == "Darwin":
        return parse_arp_text(_run(["arp", "-an"]))
    return parse_arp_text(_run(["arp", "-a"]))


def is_useful_mac(mac: str) -> bool:
    if mac in ("00:00:00:00:00:00", "ff:ff:ff:ff:ff:ff"):
        return False
    first = int(mac.split(":")[0], 16)
    return not (first & 0x01)  # escludi multicast (es. 01:00:5e:...)


def is_random_mac(mac: str) -> bool:
    """Bit 'locally administered': tipico dei MAC privati/casuali di iOS/Android/Windows."""
    return bool(int(mac.split(":")[0], 16) & 0x02)


# ---------------------------------------------------------------------------
# Nome e produttore
# ---------------------------------------------------------------------------

def reverse_dns(ip: str) -> str:
    try:
        return socket.gethostbyaddr(ip)[0]
    except (OSError, UnicodeError):
        return ""


def load_oui(path: Path) -> dict[str, str]:
    """Carica il file IEEE 'oui.txt' (https://standards-oui.ieee.org/oui/oui.txt).

    Righe utili: "AA-BB-CC   (hex)\t\tNome produttore"
    """
    db: dict[str, str] = {}
    pat = re.compile(r"^([0-9A-Fa-f]{2}-[0-9A-Fa-f]{2}-[0-9A-Fa-f]{2})\s+\(hex\)\s+(.+)$")
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            m = pat.match(line.strip())
            if m:
                db[m.group(1).replace("-", ":").lower()] = m.group(2).strip()
    return db


# ---------------------------------------------------------------------------
# Scansione (usata sia dalla riga di comando sia da web_app.py)
# ---------------------------------------------------------------------------

def resolve_network(network: str | None, my_ip: str) -> tuple[ipaddress.IPv4Network, bool]:
    """Restituisce (rete, stimata). 'stimata' e' True se si e' ripiegato su /24."""
    if network:
        return ipaddress.IPv4Network(network, strict=False), False
    prefix = detect_prefix(my_ip)
    if prefix is None:
        return ipaddress.IPv4Network(f"{my_ip}/24", strict=False), True
    return ipaddress.IPv4Network(f"{my_ip}/{prefix}", strict=False), False


def scan(net: ipaddress.IPv4Network, my_ip: str, timeout_ms: int = 1000,
         workers: int = 64, oui: dict[str, str] | None = None,
         resolve_names: bool = True, detect_roborock: bool = True,
         detect_lg: bool = True) -> list[Device]:
    """Ping sweep + tabella ARP + DNS inverso. Restituisce i dispositivi ordinati per IP."""
    hosts = [str(h) for h in net.hosts()]
    with ThreadPoolExecutor(max_workers=max(1, workers)) as pool:
        ping_ok = dict(zip(hosts, pool.map(lambda h: ping(h, timeout_ms), hosts)))

    devices: dict[str, Device] = {}
    for ip, mac in read_arp_table().items():
        if ipaddress.IPv4Address(ip) in net and is_useful_mac(mac):
            devices[ip] = Device(ip=ip, mac=mac)
    for ip, ok in ping_ok.items():
        if ok:
            devices.setdefault(ip, Device(ip=ip)).ping = True

    if ipaddress.IPv4Address(my_ip) in net:
        devices.setdefault(my_ip, Device(ip=my_ip, ping=True)).notes.append("questo computer")

    if resolve_names and devices:
        with ThreadPoolExecutor(max_workers=32) as pool:
            for dev, name in zip(devices.values(), pool.map(reverse_dns, devices.keys())):
                dev.hostname = name

    for dev in devices.values():
        if not dev.mac:
            continue
        if is_random_mac(dev.mac):
            dev.notes.append("MAC privato/casuale")
        elif oui:
            dev.vendor = oui.get(dev.mac[:8], "")
        if detect_roborock and is_roborock_mac(dev.mac):
            dev.is_roborock = True
            dev.device_type = detect_device_type(dev.mac)
            dev.notes.append(f"🤖 {dev.device_type}")
        elif detect_lg and is_lg_mac(dev.mac):
            dev.is_lg = True
            dev.device_type = "LG Electronics"
            dev.notes.append("📺 LG Electronics")

    return sorted(devices.values(), key=lambda d: ipaddress.IPv4Address(d.ip))


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------

def main() -> int:
    ap = argparse.ArgumentParser(description="Elenca i dispositivi nella rete locale.")
    ap.add_argument("-n", "--network", help="sottorete da scansionare, es. 192.168.1.0/24 "
                    "(default: rilevata automaticamente)")
    ap.add_argument("-t", "--timeout", type=int, default=1000,
                    help="timeout del ping in millisecondi (default 1000)")
    ap.add_argument("-w", "--workers", type=int, default=64,
                    help="ping in parallelo (default 64)")
    ap.add_argument("--oui", type=Path,
                    help="file oui.txt dell'IEEE per mostrare il produttore")
    ap.add_argument("--no-dns", action="store_true", help="non cercare i nomi host")
    ap.add_argument("--csv", type=Path, help="salva il risultato in un file CSV")
    ap.add_argument("--max-hosts", type=int, default=MAX_HOSTS_DEFAULT,
                    help=f"limite di sicurezza sugli indirizzi (default {MAX_HOSTS_DEFAULT})")
    ap.add_argument("--roborock", action="store_true",
                    help="evidenzia dispositivi Roborock/Xiaomi noti")
    ap.add_argument("--lg", action="store_true",
                    help="evidenzia dispositivi LG Electronics noti")
    args = ap.parse_args()
    sys.stdout.reconfigure(errors="replace")  # emoji su console/pipe non UTF-8 (Windows)

    my_ip = local_ip()
    try:
        net, guessed = resolve_network(args.network, my_ip)
    except ValueError as e:
        print(f"! Rete non valida: {e}", file=sys.stderr)
        return 2
    if guessed:
        print("! Subnet mask non rilevata, uso /24. Puoi indicarla con --network.",
              file=sys.stderr)

    n_hosts = net.num_addresses - 2 if net.prefixlen < 31 else net.num_addresses
    if n_hosts > args.max_hosts:
        print(f"! La rete {net} ha {n_hosts} indirizzi (limite {args.max_hosts}). "
              f"Usa --network con una sottorete piu' piccola o alza --max-hosts.",
              file=sys.stderr)
        return 2

    print(f"Questo computer: {my_ip}  -  rete: {net}  ({n_hosts} indirizzi)")
    print("Scansione in corso...", flush=True)

    oui = {}
    if args.oui:
        try:
            oui = load_oui(args.oui)
        except OSError as e:
            print(f"! Impossibile leggere {args.oui}: {e}", file=sys.stderr)

    rows = scan(net, my_ip, timeout_ms=args.timeout, workers=args.workers,
                oui=oui, resolve_names=not args.no_dns)

    headers = ["IP", "MAC", "Produttore", "Nome host", "Ping", "Note"]
    if args.roborock:
        headers.insert(2, "Roborock")
    if args.lg:
        # Dopo la colonna Roborock, se presente (stesso ordine delle righe)
        headers.insert(3 if args.roborock else 2, "LG")
    table = []
    for d in rows:
        row = [d.ip, d.mac or "-"]
        if args.roborock:
            row.append("🤖 SÌ" if d.is_roborock else "no")
        if args.lg:
            row.append("📺 SÌ" if d.is_lg else "no")
        row.extend([d.vendor or "-", d.hostname or "-",
                    "si" if d.ping else "no", ", ".join(d.notes)])
        table.append(row)
    widths = [max(len(h), *(len(r[i]) for r in table)) for i, h in enumerate(headers)]
    print()
    print("  ".join(h.ljust(w) for h, w in zip(headers, widths)))
    print("  ".join("-" * w for w in widths))
    for r in table:
        print("  ".join(c.ljust(w) for c, w in zip(r, widths)))
    print(f"\nDispositivi trovati: {len(rows)}")

    if args.csv:
        with open(args.csv, "w", newline="", encoding="utf-8") as f:
            w = csv.writer(f)
            w.writerow(headers)
            w.writerows(table)
        print(f"Risultato salvato in {args.csv}")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main())
    except KeyboardInterrupt:
        print("\nInterrotto.", file=sys.stderr)
        sys.exit(130)
