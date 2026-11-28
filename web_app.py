#!/usr/bin/env python3
"""
Interfaccia Web per scan_wifi.py, con controllo TV LG e Roborock.

Avvio: python web_app.py  (poi apri http://127.0.0.1:5000)
Non esporre il server fuori dal PC (-H 0.0.0.0): non c'e' autenticazione e
chiunque potrebbe accendere/spegnere la TV o comandare il robot.
"""

from __future__ import annotations

import ipaddress
import json
import re
import threading
import time
import uuid
from pathlib import Path

from flask import Flask, jsonify, render_template, request

import scan_wifi
from lg_tv_control import LGWebOSClient, load_client_key, wake_on_lan
from roborock_control import RoborockLocalAPI, valid_token

BASE_DIR = Path(__file__).parent.resolve()
MAC_PATTERN = re.compile(r"^([0-9a-fA-F]{2}[:-]){5}[0-9a-fA-F]{2}$")
MAX_JOBS = 20

app = Flask(__name__)

# Valori di default; l'interfaccia invia comunque IP/MAC a ogni richiesta.
TV_CONFIG = {"ip": "192.168.1.3", "mac": "c0:49:ef:23:01:58"}

# IP e token del Roborock salvati su disco (file escluso da git).
ROBOROCK_FILE = BASE_DIR / "roborock_config.json"


def load_roborock_config() -> dict:
    try:
        saved = json.loads(ROBOROCK_FILE.read_text(encoding="utf-8"))
        return {"ip": str(saved.get("ip", "")), "token": str(saved.get("token", ""))}
    except (OSError, ValueError, AttributeError):
        return {"ip": "", "token": ""}


ROBOROCK_CONFIG = load_roborock_config()

scan_jobs: dict[str, dict] = {}
webos_clients: dict[str, LGWebOSClient] = {}
roborock_clients: dict[tuple[str, str], RoborockLocalAPI] = {}
_lock = threading.Lock()


class BadRequest(Exception):
    """Input non valido: diventa una risposta 400."""


def error(msg: str, code: int = 400):
    return jsonify({"success": False, "error": msg}), code


@app.errorhandler(BadRequest)
def _bad_request(e):
    return error(str(e))


def json_body() -> dict:
    data = request.get_json(silent=True)
    return data if isinstance(data, dict) else {}


def check_ip(ip: str) -> str:
    try:
        return str(ipaddress.IPv4Address(ip.strip()))
    except (ValueError, AttributeError):
        raise BadRequest(f"IP non valido: {ip!r}")


def int_param(data: dict, name: str, default: int, lo: int, hi: int) -> int:
    try:
        value = int(data.get(name, default))
    except (TypeError, ValueError):
        raise BadRequest(f"'{name}' deve essere un numero")
    return max(lo, min(hi, value))


# ============================================================
# Scansione
# ============================================================

def run_scan_job(job_id: str, network: str | None, timeout: int, workers: int,
                 oui_path: Path | None, no_dns: bool, max_hosts: int,
                 detect_roborock: bool, detect_lg: bool) -> None:
    try:
        my_ip = scan_wifi.local_ip()
        net, _ = scan_wifi.resolve_network(network, my_ip)
        if net.num_addresses - 2 > max_hosts:
            raise ValueError(f"La rete {net} ha troppi indirizzi (max {max_hosts})")

        oui = scan_wifi.load_oui(oui_path) if oui_path else {}
        rows = scan_wifi.scan(net, my_ip, timeout_ms=timeout, workers=workers, oui=oui,
                              resolve_names=not no_dns, detect_roborock=detect_roborock,
                              detect_lg=detect_lg)
        devices = [{
            "ip": d.ip,
            "mac": d.mac or "-",
            "vendor": d.vendor or "-",
            "hostname": d.hostname or "-",
            "ping": "sì" if d.ping else "no",
            "notes": ", ".join(d.notes) if d.notes else "-",
            "is_roborock": d.is_roborock,
            "is_lg": d.is_lg,
            "device_type": d.device_type,
        } for d in rows]
        result = {"status": "completed", "devices": devices, "count": len(devices)}
    except Exception as e:
        result = {"status": "error", "error": str(e), "devices": [], "count": 0}
    result["finished"] = time.time()
    scan_jobs[job_id] = result


def prune_jobs() -> None:
    """Tiene solo gli ultimi MAX_JOBS job conclusi."""
    done = sorted((j["finished"], k) for k, j in list(scan_jobs.items()) if "finished" in j)
    for _, key in done[:-MAX_JOBS]:
        scan_jobs.pop(key, None)


@app.route("/")
def index():
    return render_template("index.html")


@app.route("/api/scan", methods=["POST"])
def start_scan():
    data = json_body()
    network = (data.get("network") or "").strip() or None
    if network:
        try:
            ipaddress.IPv4Network(network, strict=False)
        except ValueError as e:
            raise BadRequest(f"Sottorete non valida: {e}")

    oui_path = None
    if data.get("oui_file"):
        # Il percorso arriva dal browser: solo file dentro la cartella del progetto
        candidate = (BASE_DIR / str(data["oui_file"])).resolve()
        if not candidate.is_relative_to(BASE_DIR) or not candidate.is_file():
            raise BadRequest("File OUI non valido (deve stare nella cartella del progetto)")
        oui_path = candidate

    prune_jobs()
    job_id = uuid.uuid4().hex
    scan_jobs[job_id] = {"status": "running", "devices": [], "count": 0}
    threading.Thread(target=run_scan_job, daemon=True, args=(
        job_id, network,
        int_param(data, "timeout", 1000, 100, 10000),
        int_param(data, "workers", 64, 1, 256),
        oui_path,
        bool(data.get("no_dns", False)),
        int_param(data, "max_hosts", 1024, 1, 65536),
        bool(data.get("detect_roborock", True)),
        bool(data.get("detect_lg", True)),
    )).start()
    return jsonify({"job_id": job_id})


@app.route("/api/scan/<job_id>")
def get_scan_status(job_id):
    job = scan_jobs.get(job_id)
    if not job:
        return jsonify({"status": "error", "error": "Job non trovato"}), 404
    return jsonify(job)


@app.route("/api/my_ip")
def get_my_ip():
    try:
        ip = scan_wifi.local_ip()
        net, guessed = scan_wifi.resolve_network(None, ip)
        return jsonify({"ip": ip, "network": f"{net} (stimata)" if guessed else str(net)})
    except Exception as e:
        return jsonify({"error": str(e)}), 500


# ============================================================
# TV LG
# ============================================================

def tv_config() -> dict:
    data = json_body()
    ip = check_ip(data.get("ip") or TV_CONFIG["ip"])
    mac = (data.get("mac") or TV_CONFIG["mac"]).strip()
    if not MAC_PATTERN.match(mac):
        raise BadRequest("MAC non valido (formato: aa:bb:cc:dd:ee:ff)")
    return {"ip": ip, "mac": mac.lower()}


def tv_client(ip: str) -> LGWebOSClient:
    """Client connesso per l'IP; si ricollega se la connessione e' caduta."""
    with _lock:
        client = webos_clients.get(ip)
    if client and client.connected:
        return client
    client = LGWebOSClient(ip)
    client.connect()  # ConnectionError gestita da tv_command
    with _lock:
        old = webos_clients.get(ip)
        webos_clients[ip] = client
    if old and old is not client:
        old.close()
    return client


def tv_command(action):
    """Esegue action(client) e converte gli errori in risposte JSON."""
    try:
        return action(tv_client(tv_config()["ip"]))
    except BadRequest:
        raise
    except ImportError:
        return error("websocket-client non installato: pip install websocket-client", 500)
    except ConnectionError as e:
        return error(f"{e}. Accendi la TV e accetta la richiesta di collegamento.")
    except Exception as e:
        return error(str(e), 500)


@app.route("/api/tv/wake", methods=["POST"])
def tv_wake():
    cfg = tv_config()
    try:
        wake_on_lan(cfg["mac"])
    except OSError as e:
        return error(str(e), 500)
    return jsonify({"success": True, "message": f"Magic packet inviato a {cfg['ip']} ({cfg['mac']})"})


@app.route("/api/tv/connect", methods=["POST"])
def tv_connect():
    def act(client):
        return jsonify({"success": True, "message": f"Connesso a {client.host}"})
    return tv_command(act)


@app.route("/api/tv/power_off", methods=["POST"])
def tv_power_off():
    def act(client):
        if client.power_off():
            client.close()
            with _lock:
                webos_clients.pop(client.host, None)
            return jsonify({"success": True, "message": "TV spenta"})
        return error("Comando spegnimento fallito")
    return tv_command(act)


@app.route("/api/tv/volume", methods=["POST"])
def tv_volume():
    level = int_param(json_body(), "level", 50, 0, 100)

    def act(client):
        if client.set_volume(level):
            return jsonify({"success": True, "message": f"Volume impostato a {level}"})
        return error("Comando volume fallito")
    return tv_command(act)


@app.route("/api/tv/get_volume", methods=["POST"])
def tv_get_volume():
    return tv_command(lambda client: jsonify({"success": True, **client.get_volume()}))


@app.route("/api/tv/mute", methods=["POST"])
def tv_mute():
    mute_on = bool(json_body().get("mute", True))

    def act(client):
        if client.mute(mute_on):
            return jsonify({"success": True, "message": f"Muto {'attivato' if mute_on else 'disattivato'}"})
        return error("Comando muto fallito")
    return tv_command(act)


@app.route("/api/tv/apps", methods=["POST"])
def tv_get_apps():
    def act(client):
        apps = [{"id": a.get("id"), "title": a.get("title")} for a in client.get_apps()
                if a.get("id") and a.get("visible", True)]
        return jsonify({"success": True, "apps": sorted(apps, key=lambda a: (a["title"] or a["id"]).lower())})
    return tv_command(act)


@app.route("/api/tv/launch_app", methods=["POST"])
def tv_launch_app():
    app_id = str(json_body().get("app_id") or "").strip()
    if not app_id:
        raise BadRequest("app_id richiesto")

    def act(client):
        if client.launch_app(app_id):
            return jsonify({"success": True, "message": f"App {app_id} avviata"})
        return error("Avvio app fallito")
    return tv_command(act)


@app.route("/api/tv/channel", methods=["POST"])
def tv_channel():
    """Cambio canale: {"action": "up"|"down"} oppure {"channel_id": ...} / {"number": ...}."""
    data = json_body()
    action = data.get("action")
    channel_id = str(data.get("channel_id") or "").strip()
    number = str(data.get("number") or "").strip()
    if action not in ("up", "down", None):
        raise BadRequest("action deve essere 'up' o 'down'")
    if not action and not channel_id and not number:
        raise BadRequest("Serve action, channel_id o number")
    if number and not re.fullmatch(r"\d{1,4}(-\d{1,3})?", number):
        raise BadRequest("Numero canale non valido")

    def act(client):
        if action == "up":
            ok = client.channel_up()
        elif action == "down":
            ok = client.channel_down()
        else:
            ok = client.open_channel(channel_id or None, number or None)
        if not ok:
            return error("Cambio canale fallito (la TV e' sull'ingresso TV/antenna?)")
        return jsonify({"success": True, "channel": client.get_current_channel()})
    return tv_command(act)


@app.route("/api/tv/current_channel", methods=["POST"])
def tv_current_channel():
    return tv_command(lambda client: jsonify({"success": True, "channel": client.get_current_channel()}))


@app.route("/api/tv/channels", methods=["POST"])
def tv_channels():
    def act(client):
        channels = client.get_channels()
        if not channels:
            return error("Nessun canale ricevuto (serve l'ingresso TV e il permesso lista canali: "
                         "elimina tv_keys.json e riconnetti se la TV non lo concede)")
        return jsonify({"success": True, "channels": channels})
    return tv_command(act)


@app.route("/api/tv/status", methods=["GET", "POST"])
def tv_status():
    cfg = tv_config()
    with _lock:
        client = webos_clients.get(cfg["ip"])
    return jsonify({
        "ip": cfg["ip"],
        "mac": cfg["mac"],
        "has_client_key": load_client_key(cfg["ip"]) is not None,
        "connected": bool(client and client.connected),
    })


@app.route("/api/tv/config", methods=["POST"])
def tv_save_config():
    cfg = tv_config()
    TV_CONFIG.update(cfg)
    # Chiudi le connessioni verso IP diversi da quello nuovo
    with _lock:
        stale = [ip for ip in webos_clients if ip != cfg["ip"]]
        clients = [webos_clients.pop(ip) for ip in stale]
    for c in clients:
        c.close()
    return jsonify({"success": True, "message": f"Configurazione TV aggiornata: {cfg['ip']} ({cfg['mac']})",
                    "config": cfg})


# ============================================================
# Roborock
# ============================================================

def roborock_client() -> RoborockLocalAPI:
    data = json_body()
    ip = check_ip(data.get("ip") or ROBOROCK_CONFIG["ip"])
    token = (data.get("token") or ROBOROCK_CONFIG["token"]).strip().lower()
    if not valid_token(token):
        raise BadRequest("Token mancante o non valido (32 caratteri esadecimali)")
    with _lock:
        client = roborock_clients.get((ip, token))
        if client is None:
            client = roborock_clients[(ip, token)] = RoborockLocalAPI(ip, token)
    return client


def roborock_command(action, message: str):
    resp = action(roborock_client())
    if "error" in resp:
        err = resp["error"]
        return error(err.get("message", str(err)) if isinstance(err, dict) else str(err))
    return jsonify({"success": True, "message": message, "result": resp.get("result")})


@app.route("/api/roborock/config", methods=["GET"])
def roborock_get_config():
    # Il token non viene mai rimandato al browser: solo se c'e' o no.
    return jsonify({"ip": ROBOROCK_CONFIG["ip"], "has_token": bool(ROBOROCK_CONFIG["token"])})


@app.route("/api/roborock/config", methods=["POST"])
def roborock_save_config():
    data = json_body()
    ip = check_ip(data.get("ip", ""))
    token = str(data.get("token") or "").strip().lower()
    if data.get("forget_token"):
        token = ""
    elif not token:
        token = ROBOROCK_CONFIG["token"]  # campo vuoto: tieni quello salvato
    elif not valid_token(token):
        raise BadRequest("Token non valido (32 caratteri esadecimali)")
    ROBOROCK_CONFIG.update(ip=ip, token=token)
    try:
        ROBOROCK_FILE.write_text(json.dumps(ROBOROCK_CONFIG, indent=2), encoding="utf-8")
        saved = "salvata"
    except OSError as e:
        saved = f"non salvata su disco ({e})"
    return jsonify({"success": True, "has_token": bool(token),
                    "message": f"Configurazione Roborock {saved}: {ip}"
                               + ("" if token else " (nessun token)")})


@app.route("/api/roborock/status", methods=["POST"])
def roborock_status():
    resp = roborock_client().get_status()
    if "error" in resp:
        err = resp["error"]
        return error(err.get("message", str(err)) if isinstance(err, dict) else str(err))
    result = resp.get("result")
    status = result[0] if isinstance(result, list) and result else result
    return jsonify({"success": True, "status": status})


@app.route("/api/roborock/start_clean", methods=["POST"])
def roborock_start():
    mode = int_param(json_body(), "mode", 0, 0, 4)
    return roborock_command(lambda c: c.start_clean(mode), "Pulizia avviata")


@app.route("/api/roborock/stop_clean", methods=["POST"])
def roborock_stop():
    return roborock_command(lambda c: c.stop_clean(), "Pulizia fermata")


@app.route("/api/roborock/pause_clean", methods=["POST"])
def roborock_pause():
    return roborock_command(lambda c: c.pause_clean(), "Pulizia in pausa")


@app.route("/api/roborock/home", methods=["POST"])
def roborock_home():
    return roborock_command(lambda c: c.home(), "Ritorno alla base")


@app.route("/api/roborock/find_me", methods=["POST"])
def roborock_find_me():
    return roborock_command(lambda c: c.find_me(), "Il robot sta suonando")


def main():
    import argparse
    parser = argparse.ArgumentParser(description="Interfaccia Web per scan_wifi")
    parser.add_argument("-p", "--port", type=int, default=5000, help="porta (default 5000)")
    parser.add_argument("-H", "--host", default="127.0.0.1",
                        help="indirizzo di ascolto (default 127.0.0.1; non c'e' autenticazione)")
    parser.add_argument("--debug", action="store_true", help="modalità debug")
    args = parser.parse_args()
    import sys
    sys.stdout.reconfigure(errors="replace")  # emoji su console/pipe non UTF-8 (Windows)

    if args.host not in ("127.0.0.1", "localhost"):
        print("⚠️  Server raggiungibile da altri dispositivi e senza autenticazione!")
    print(f"🌐 Interfaccia web su http://{args.host}:{args.port}  (Ctrl+C per fermare)")
    # threaded=True e' il default; il debug reloader avvierebbe due processi
    app.run(host=args.host, port=args.port, debug=args.debug, use_reloader=False)


if __name__ == "__main__":
    main()
