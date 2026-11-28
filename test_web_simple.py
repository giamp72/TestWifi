import urllib.request
import json

print("Test API su server già avviato (porta 5000)...")

try:
    # Test my_ip
    resp = urllib.request.urlopen('http://127.0.0.1:5000/api/my_ip')
    print('my_ip:', json.load(resp))
    
    # Avvia scansione
    req = urllib.request.Request(
        'http://127.0.0.1:5000/api/scan',
        data=json.dumps({'network': '192.168.1.0/24', 'timeout': 500, 'detect_roborock': True}).encode(),
        headers={'Content-Type': 'application/json'},
        method='POST'
    )
    resp = urllib.request.urlopen(req)
    job = json.load(resp)
    print('Job:', job)
    job_id = job['job_id']
    
    # Poll per risultati
    import time
    for i in range(20):
        time.sleep(1)
        resp = urllib.request.urlopen('http://127.0.0.1:5000/api/scan/' + job_id)
        j = json.load(resp)
        roborock_count = sum(1 for d in j.get('devices', []) if d.get('is_roborock'))
        print(f'  {i+1}s: status={j.get("status")}, count={j.get("count")}, roborock={roborock_count}')
        if j.get('status') in ('completed', 'error'):
            if j.get('status') == 'completed':
                for d in j.get('devices', []):
                    if d.get('is_roborock'):
                        print(f'    🤖 ROBOROCK: {d["ip"]} - {d["mac"]} - {d["vendor"]}')
            break
    
    print('Test completato')
except Exception as e:
    print(f'Errore: {e}')