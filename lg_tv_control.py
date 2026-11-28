#!/usr/bin/env python3
"""
Controllo TV LG webOS: accensione (Wake on LAN), spegnimento, volume, app.

- Accensione: Wake on LAN. Sulla TV va attivato "Accendi tramite Wi-Fi/LAN"
  (Impostazioni -> Generale -> Dispositivi -> ... a seconda del modello).
- Comandi: protocollo SSAP via WebSocket. Non serve la Developer Mode: al primo
  collegamento la TV mostra una richiesta di autorizzazione da accettare col
  telecomando. La "client key" ottenuta viene salvata in tv_keys.json, cosi'
  la richiesta non ricompare ai collegamenti successivi.

Richiede: pip install websocket-client
"""

from __future__ import annotations

import json
import socket
import ssl
import threading
from pathlib import Path

KEYS_FILE = Path(__file__).with_name("tv_keys.json")
_keys_lock = threading.Lock()

PAIRING_TIMEOUT = 60   # secondi per accettare la richiesta sulla TV
COMMAND_TIMEOUT = 5


# ---------------------------------------------------------------------------
# Client key persistenti (una per IP)
# ---------------------------------------------------------------------------

def load_client_key(ip: str) -> str | None:
    with _keys_lock:
        try:
            return json.loads(KEYS_FILE.read_text(encoding="utf-8")).get(ip)
        except (OSError, ValueError):
            return None


def save_client_key(ip: str, key: str) -> None:
    with _keys_lock:
        try:
            keys = json.loads(KEYS_FILE.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            keys = {}
        keys[ip] = key
        KEYS_FILE.write_text(json.dumps(keys, indent=2), encoding="utf-8")


# ---------------------------------------------------------------------------
# Wake on LAN
# ---------------------------------------------------------------------------

def wake_on_lan(mac: str, broadcast: str = "255.255.255.255", port: int = 9) -> None:
    """Invia il Magic Packet (6 x 0xFF + 16 x MAC)."""
    mac_hex = mac.replace(":", "").replace("-", "")
    if len(mac_hex) != 12:
        raise ValueError(f"MAC non valido: {mac}")
    magic = b"\xff" * 6 + bytes.fromhex(mac_hex) * 16
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(magic, (broadcast, port))


# ---------------------------------------------------------------------------
# Client SSAP
# ---------------------------------------------------------------------------

REGISTER_MANIFEST = {
    "manifestVersion": 1,
    "appVersion": "1.1",
    "signed": {
        "appId": "com.testwifi.controller",
        "vendorId": "com.testwifi",
        "localizedAppNames": {"": "TestWifi Controller"},
        "permissions": ["CONTROL_POWER", "CONTROL_AUDIO", "CONTROL_INPUT_TV",
                        "LAUNCH", "READ_INSTALLED_APPS", "READ_CURRENT_CHANNEL"],
        "serial": "testwifi-1",
    },
    "permissions": ["CONTROL_POWER", "CONTROL_AUDIO", "CONTROL_INPUT_TV",
                    "LAUNCH", "READ_INSTALLED_APPS", "READ_CURRENT_CHANNEL",
                    "READ_TV_CHANNEL_LIST", "CONTROL_DISPLAY", "TEST_SECURE", "READ_TV_CURRENT_TIME"],
    "signatures": [{"signatureVersion": 1, "signature": ""}],
}


class LGWebOSClient:
    """Client SSAP thread-safe: un comando alla volta per connessione."""

    def __init__(self, host: str, client_key: str | None = None):
        self.host = host
        self.client_key = client_key if client_key is not None else load_client_key(host)
        self.ws = None
        self.request_id = 0
        self.connected = False
        self._lock = threading.Lock()

    # -- connessione ---------------------------------------------------------

    def connect(self) -> bool:
        """Prova ws://:3000 e poi wss://:3001 (firmware recenti accettano solo wss)."""
        import websocket  # websocket-client

        last_error = None
        for url, sslopt in ((f"ws://{self.host}:3000", None),
                            (f"wss://{self.host}:3001", {"cert_reqs": ssl.CERT_NONE})):
            try:
                self.ws = websocket.create_connection(url, timeout=COMMAND_TIMEOUT,
                                                      sslopt=sslopt or {})
            except Exception as e:  # rete, rifiuto, handshake TLS...
                last_error = e
                continue
            try:
                if self._register():
                    self.connected = True
                    return True
            except Exception as e:
                last_error = e
            self.close()
        if last_error:
            raise ConnectionError(f"TV {self.host} non raggiungibile: {last_error}")
        return False

    def _register(self) -> bool:
        payload = {"pairingType": "PROMPT", "manifest": REGISTER_MANIFEST}
        if self.client_key:
            payload["client-key"] = self.client_key
        self.ws.send(json.dumps({"id": "register_0", "type": "register", "payload": payload}))

        # Se serve la conferma sulla TV, arriva prima un messaggio "response"
        # con pairingType=PROMPT: aspettiamo che l'utente accetti.
        self.ws.settimeout(PAIRING_TIMEOUT)
        while True:
            msg = json.loads(self.ws.recv())
            if msg.get("type") == "registered":
                key = msg.get("payload", {}).get("client-key")
                if key and key != self.client_key:
                    self.client_key = key
                    save_client_key(self.host, key)
                self.ws.settimeout(COMMAND_TIMEOUT)
                return True
            if msg.get("type") == "error":
                raise ConnectionError(f"Pairing rifiutato: {msg.get('error')}")
            # "response" (richiesta mostrata sulla TV): continua ad aspettare

    def close(self) -> None:
        if self.ws:
            try:
                self.ws.close()
            except Exception:
                pass
        self.ws = None
        self.connected = False

    # -- comandi -------------------------------------------------------------

    def send_command(self, uri: str, params: dict | None = None) -> dict:
        with self._lock:
            if not self.connected or not self.ws:
                return {"error": "Non connesso"}
            self.request_id += 1
            req_id = f"req_{self.request_id}"
            try:
                self.ws.send(json.dumps({"id": req_id, "type": "request",
                                         "uri": uri, "payload": params or {}}))
                # Ignora eventuali messaggi non correlati (es. notifiche)
                while True:
                    msg = json.loads(self.ws.recv())
                    if msg.get("id") == req_id:
                        return msg
            except Exception as e:
                self.close()
                return {"error": str(e)}

    def _ok(self, resp: dict) -> bool:
        return resp.get("type") == "response" and resp.get("payload", {}).get("returnValue", False)

    def power_off(self) -> bool:
        return self._ok(self.send_command("ssap://system/turnOff"))

    def set_volume(self, level: int) -> bool:
        level = max(0, min(100, int(level)))
        return self._ok(self.send_command("ssap://audio/setVolume", {"volume": level}))

    def get_volume(self) -> dict:
        payload = self.send_command("ssap://audio/getVolume").get("payload", {})
        # Firmware diversi: {"volume": n, "muted": b} oppure {"volumeStatus": {...}}
        status = payload.get("volumeStatus", payload)
        return {"volume": status.get("volume"),
                "muted": status.get("muted", status.get("muteStatus"))}

    def mute(self, on: bool = True) -> bool:
        return self._ok(self.send_command("ssap://audio/setMute", {"mute": bool(on)}))

    def launch_app(self, app_id: str) -> bool:
        return self._ok(self.send_command("ssap://system.launcher/launch", {"id": app_id}))

    def get_apps(self) -> list:
        resp = self.send_command("ssap://com.webos.applicationManager/listApps")
        return resp.get("payload", {}).get("apps", [])

    # --- Canali (ingresso TV/antenna) ---

    def channel_up(self) -> bool:
        return self._ok(self.send_command("ssap://tv/channelUp"))

    def channel_down(self) -> bool:
        return self._ok(self.send_command("ssap://tv/channelDown"))

    def get_current_channel(self) -> dict:
        p = self.send_command("ssap://tv/getCurrentChannel").get("payload", {})
        return {"id": p.get("channelId"), "number": p.get("channelNumber"),
                "name": p.get("channelName")}

    def get_channels(self) -> list:
        p = self.send_command("ssap://tv/getChannelList").get("payload", {})
        return [{"id": c.get("channelId"), "number": c.get("channelNumber"),
                 "name": c.get("channelName")}
                for c in p.get("channelList", []) if c.get("channelId")]

    def open_channel(self, channel_id: str = None, number: str = None) -> bool:
        """Sintonizza per channelId; con il solo numero lo cerca nella lista canali."""
        if not channel_id and number:
            match = next((c for c in self.get_channels()
                          if str(c["number"]) == str(number)), None)
            if match:
                channel_id = match["id"]
        params = {"channelId": channel_id} if channel_id else {"channelNumber": str(number)}
        return self._ok(self.send_command("ssap://tv/openChannel", params))


# ---------------------------------------------------------------------------
# Riga di comando
# ---------------------------------------------------------------------------

def main() -> int:
    import argparse
    ap = argparse.ArgumentParser(description="Controllo TV LG webOS")
    ap.add_argument("ip", help="IP della TV")
    ap.add_argument("--mac", help="MAC della TV (serve per 'on')")
    ap.add_argument("action", choices=["on", "off", "volume", "mute", "unmute", "apps", "launch"])
    ap.add_argument("value", nargs="?", help="livello volume o id app")
    args = ap.parse_args()

    if args.action == "on":
        if not args.mac:
            ap.error("'on' richiede --mac")
        wake_on_lan(args.mac)
        print(f"Magic packet inviato a {args.mac}. Attendi 10-30 secondi.")
        return 0

    tv = LGWebOSClient(args.ip)
    print(f"Connessione a {args.ip} (se richiesto, accetta sulla TV)...")
    try:
        tv.connect()
    except ConnectionError as e:
        print(e)
        return 1
    try:
        if args.action == "off":
            ok = tv.power_off()
        elif args.action == "volume":
            ok = tv.set_volume(int(args.value or 20))
        elif args.action in ("mute", "unmute"):
            ok = tv.mute(args.action == "mute")
        elif args.action == "launch":
            ok = tv.launch_app(args.value or "netflix")
        else:
            for app in tv.get_apps():
                print(f"  {app.get('id')}: {app.get('title')}")
            ok = True
        print("OK" if ok else "Comando fallito")
        return 0 if ok else 1
    finally:
        tv.close()


if __name__ == "__main__":
    raise SystemExit(main())
