import scan_wifi

arp = scan_wifi.read_arp_table()
print(f'ARP entries: {len(arp)}')
for ip, mac in list(arp.items())[:10]:
    print(f'  {ip} -> {mac}')