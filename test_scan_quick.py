"""Ping sweep veloce di 192.168.1.0/24 (o della rete passata come argomento)."""
import ipaddress
import sys
from concurrent.futures import ThreadPoolExecutor

import scan_wifi

net = ipaddress.IPv4Network(sys.argv[1] if len(sys.argv) > 1 else "192.168.1.0/24", strict=False)
hosts = [str(h) for h in net.hosts()]
print(f"Hosts: {len(hosts)}")

with ThreadPoolExecutor(64) as pool:
    alive = [ip for ip, ok in zip(hosts, pool.map(lambda h: scan_wifi.ping(h, 300), hosts)) if ok]

print(f"Attivi: {len(alive)}")
for ip in alive:
    print(f"  {ip}")
