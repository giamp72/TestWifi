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


@dataclass
class Device:
    ip: str
    mac: str = ""
    hostname: str = ""
    vendor: str = ""
    ping: bool = False
    notes: list[str] = field(default_factory=list)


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
    args = ap.parse_args()

    my_ip = local_ip()
    if args.network:
        net = ipaddress.IPv4Network(args.network, strict=False)
    else:
        prefix = detect_prefix(my_ip)
        if prefix is None:
            print("! Subnet mask non rilevata, uso /24. Puoi indicarla con --network.",
                  file=sys.stderr)
            prefix = 24
        net = ipaddress.IPv4Network(f"{my_ip}/{prefix}", strict=False)

    hosts = [str(h) for h in net.hosts()]
    if len(hosts) > args.max_hosts:
        print(f"! La rete {net} ha {len(hosts)} indirizzi (limite {args.max_hosts}). "
              f"Usa --network con una sottorete piu' piccola o alza --max-hosts.",
              file=sys.stderr)
        return 2

    print(f"Questo computer: {my_ip}  -  rete: {net}  ({len(hosts)} indirizzi)")
    print("Scansione in corso...", flush=True)

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        ping_ok = dict(zip(hosts, pool.map(lambda h: ping(h, args.timeout), hosts)))

    arp = read_arp_table()
    devices: dict[str, Device] = {}
    for ip, mac in arp.items():
        if ipaddress.IPv4Address(ip) in net and is_useful_mac(mac):
            devices[ip] = Device(ip=ip, mac=mac)
    for ip, ok in ping_ok.items():
        if ok:
            devices.setdefault(ip, Device(ip=ip)).ping = True

    devices.setdefault(my_ip, Device(ip=my_ip, ping=True)).notes.append("questo computer")

    oui = {}
    if args.oui:
        try:
            oui = load_oui(args.oui)
        except OSError as e:
            print(f"! Impossibile leggere {args.oui}: {e}", file=sys.stderr)

    if not args.no_dns:
        with ThreadPoolExecutor(max_workers=32) as pool:
            for dev, name in zip(devices.values(),
                                 pool.map(reverse_dns, devices.keys())):
                dev.hostname = name

    for dev in devices.values():
        if dev.mac:
            if is_random_mac(dev.mac):
                dev.notes.append("MAC privato/casuale")
            elif oui:
                dev.vendor = oui.get(dev.mac[:8], "")

    rows = sorted(devices.values(), key=lambda d: ipaddress.IPv4Address(d.ip))

    headers = ["IP", "MAC", "Produttore", "Nome host", "Ping", "Note"]
    table = [[d.ip, d.mac or "-", d.vendor or "-", d.hostname or "-",
              "si" if d.ping else "no", ", ".join(d.notes)] for d in rows]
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
