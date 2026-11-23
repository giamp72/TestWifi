# TestWifi

`scan_wifi.py` elenca i dispositivi collegati alla rete locale (Wi-Fi o cavo):
IP, MAC, produttore (opzionale), nome host e risposta al ping.

Funziona su **Windows, macOS e Linux** con Python 3.8+ e **solo la libreria standard**:
non serve installare nulla né avere permessi di amministratore.

> Usalo solo sulla tua rete o su reti per cui hai l'autorizzazione.

## Uso

```bash
python3 scan_wifi.py                          # rileva la rete da solo
python3 scan_wifi.py --network 192.168.1.0/24 # sottorete esplicita
python3 scan_wifi.py --csv dispositivi.csv    # salva anche in CSV
python3 scan_wifi.py --oui oui.txt            # mostra il produttore
python3 scan_wifi.py --help                   # tutte le opzioni
```

Su Windows usa `py scan_wifi.py` oppure `python scan_wifi.py`.

### Produttore (opzionale)

Per vedere il produttore scarica una volta il registro ufficiale IEEE
(circa 6 MB) e passalo con `--oui`:

- <https://standards-oui.ieee.org/oui/oui.txt>

La ricerca avviene in locale: gli indirizzi MAC non vengono inviati a nessun servizio esterno.

## Come funziona

1. Rileva l'IP del computer e la subnet mask (`ip`/`ifconfig`/`ipconfig`).
   Se non ci riesce usa `/24`.
2. Manda un ping in parallelo a ogni indirizzo. Serve soprattutto a popolare
   la tabella ARP: molti dispositivi bloccano il ping ma rispondono all'ARP.
3. Legge la tabella ARP (`/proc/net/arp`, `ip neigh` o `arp -a`).
4. Cerca il nome host con il DNS inverso (disattivabile con `--no-dns`).

## Limiti

- **MAC privati/casuali**: iPhone, Android e Windows recenti usano un MAC diverso
  per ogni rete. Lo script li segnala ("MAC privato/casuale") e non mostra il
  produttore, perché non corrisponde a nessun costruttore reale.
- **Isolamento dei client** (reti ospiti, alcuni hotspot): gli altri dispositivi
  sono invisibili dal tuo PC. Il pannello del router li vede comunque.
- **Dispositivi in standby profondo** possono non rispondere a nessuna richiesta.
- Il **MAC del tuo computer** non compare nella tabella ARP, quindi nella sua riga risulta "-".
- Il **nome host** compare solo se il router (o un server DNS locale) lo registra.
- Gestisce solo **IPv4**.

Per l'elenco più completo il riferimento resta la lista "Dispositivi connessi" / "Client DHCP" del router.
