#!/usr/bin/env python3
"""
Controllo Roborock in rete locale (protocollo miIO, UDP 54321).

Serve il token del robot (32 caratteri esadecimali). Con i firmware attuali
il token NON si ottiene dalla rete: va estratto dall'account Xiaomi/Roborock,
ad esempio con "Xiaomi Cloud Tokens Extractor". Funziona solo con robot
associati all'app Mi Home (non con quelli associati solo all'app Roborock
recente, che usano un protocollo diverso).

Formato pacchetto miIO (header 32 byte, interi big-endian):
  0x2131 | lunghezza totale (2) | 0x00000000 (4) | device id (4) | stamp (4) | checksum MD5 (16)
  seguito dal JSON cifrato AES-128-CBC con chiave = md5(token), IV = md5(chiave + token).
  Il checksum e' md5(header[0:16] + token + dati cifrati).
"""

from __future__ import annotations

import hashlib
import json
import socket
import threading
import time

PORT = 54321
TIMEOUT = 5.0
HELLO = bytes.fromhex("21310020" + "ff" * 28)

# Velocita' aspirazione (set_custom_mode) per la select "Modalita' Pulizia".
FAN_SPEEDS = {1: 101, 2: 102, 3: 103, 4: 104}  # silenzioso, bilanciato, turbo, max


def _md5(data: bytes) -> bytes:
    return hashlib.md5(data).digest()


def valid_token(token: str) -> bool:
    try:
        return len(bytes.fromhex(token)) == 16
    except (ValueError, TypeError):
        return False


class RoborockLocalAPI:
    """Client miIO minimale. Thread-safe: un comando alla volta."""

    def __init__(self, ip: str, token: str):
        if not valid_token(token):
            raise ValueError("Token non valido: servono 32 caratteri esadecimali")
        self.ip = ip
        self.token = bytes.fromhex(token)
        self.key = _md5(self.token)
        self.iv = _md5(self.key + self.token)
        self.device_id = 0
        self.stamp = 0
        self.stamp_at = 0.0
        self.request_id = int(time.time()) % 10000 * 10
        self._lock = threading.Lock()

    # -- cifratura -----------------------------------------------------------

    def _encrypt(self, data: bytes) -> bytes:
        from Crypto.Cipher import AES
        pad = 16 - len(data) % 16
        return AES.new(self.key, AES.MODE_CBC, self.iv).encrypt(data + bytes([pad]) * pad)

    def _decrypt(self, data: bytes) -> bytes:
        from Crypto.Cipher import AES
        plain = AES.new(self.key, AES.MODE_CBC, self.iv).decrypt(data)
        pad = plain[-1]
        if not 1 <= pad <= 16:
            raise ValueError("Padding non valido: token errato?")
        return plain[:-pad]

    # -- trasporto -----------------------------------------------------------

    def _exchange(self, packet: bytes) -> bytes:
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            sock.settimeout(TIMEOUT)
            sock.sendto(packet, (self.ip, PORT))
            data, _ = sock.recvfrom(4096)
            return data

    def _handshake(self) -> None:
        resp = self._exchange(HELLO)
        if len(resp) < 32 or resp[:2] != b"\x21\x31":
            raise ConnectionError("Risposta handshake non valida")
        self.device_id = int.from_bytes(resp[8:12], "big")
        self.stamp = int.from_bytes(resp[12:16], "big")
        self.stamp_at = time.monotonic()

    def _build(self, payload: bytes) -> bytes:
        encrypted = self._encrypt(payload)
        stamp = self.stamp + int(time.monotonic() - self.stamp_at)
        header = (b"\x21\x31" + (32 + len(encrypted)).to_bytes(2, "big") + b"\x00" * 4
                  + self.device_id.to_bytes(4, "big") + stamp.to_bytes(4, "big"))
        checksum = _md5(header + self.token + encrypted)
        return header + checksum + encrypted

    def send_command(self, method: str, params: list | dict | None = None) -> dict:
        """Invia un comando e restituisce la risposta JSON, o {"error": "..."}."""
        with self._lock:
            try:
                # Handshake se mai fatto o se e' passato troppo tempo
                if not self.stamp_at or time.monotonic() - self.stamp_at > 120:
                    self._handshake()
                self.request_id += 1
                body = json.dumps({"id": self.request_id, "method": method,
                                   "params": params if params is not None else []})
                resp = self._exchange(self._build(body.encode()))
                if len(resp) <= 32:
                    return {"error": "Risposta vuota (token errato?)"}
                text = self._decrypt(resp[32:]).rstrip(b"\x00").decode("utf-8", "replace")
                return json.loads(text)
            except socket.timeout:
                self.stamp_at = 0.0  # rifai l'handshake al prossimo tentativo
                return {"error": f"Nessuna risposta da {self.ip}:{PORT} (IP o token errati?)"}
            except Exception as e:
                self.stamp_at = 0.0
                return {"error": str(e)}

    # -- comandi -------------------------------------------------------------

    def get_status(self) -> dict:
        return self.send_command("get_status")

    def start_clean(self, mode: int = 0) -> dict:
        """mode 0 = lascia la velocita' attuale, 1-4 = silenzioso/bilanciato/turbo/max."""
        if mode in FAN_SPEEDS:
            resp = self.send_command("set_custom_mode", [FAN_SPEEDS[mode]])
            if "error" in resp:
                return resp
        return self.send_command("app_start")

    def stop_clean(self) -> dict:
        return self.send_command("app_stop")

    def pause_clean(self) -> dict:
        return self.send_command("app_pause")

    def home(self) -> dict:
        return self.send_command("app_charge")

    def find_me(self) -> dict:
        return self.send_command("find_me", [""])

    def get_consumable(self) -> dict:
        return self.send_command("get_consumable")


def discover(ip: str, timeout: float = 3.0) -> dict | None:
    """Handshake miIO: dice se il dispositivo risponde e il suo device id.

    Il campo 'token' e' valorizzato solo se il dispositivo lo espone ancora
    (firmware molto vecchi o non associati); di solito e' None.
    """
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.settimeout(timeout)
        sock.sendto(HELLO, (ip, PORT))
        try:
            data, _ = sock.recvfrom(1024)
        except socket.timeout:
            return None
    if len(data) < 32:
        return None
    raw = data[16:32]
    token = None if raw in (b"\x00" * 16, b"\xff" * 16) else raw.hex()
    return {"device_id": int.from_bytes(data[8:12], "big"), "token": token}


def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Controllo Roborock (miIO locale)")
    ap.add_argument("ip")
    ap.add_argument("action", choices=["discover", "status", "start", "stop", "pause",
                                       "home", "find", "consumables"])
    ap.add_argument("--token", help="token 32 caratteri hex")
    args = ap.parse_args()

    if args.action == "discover":
        info = discover(args.ip)
        if not info:
            print("Nessuna risposta miIO (porta UDP 54321).")
            return 1
        print(f"Device id: {info['device_id']}")
        print(f"Token: {info['token'] or 'non esposto (estrailo dal cloud Xiaomi)'}")
        return 0

    if not args.token or not valid_token(args.token):
        ap.error("serve --token con 32 caratteri esadecimali")
    api = RoborockLocalAPI(args.ip, args.token)
    action = {"status": api.get_status, "start": api.start_clean, "stop": api.stop_clean,
              "pause": api.pause_clean, "home": api.home, "find": api.find_me,
              "consumables": api.get_consumable}[args.action]
    resp = action()
    print(json.dumps(resp, indent=2, ensure_ascii=False))
    return 1 if "error" in resp else 0


if __name__ == "__main__":
    raise SystemExit(main())
