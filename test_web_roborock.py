import subprocess
import time
import urllib.request
import json
import sys
import os
sys.stdout.reconfigure(errors="replace")  # emoji su console/pipe non UTF-8 (Windows)

print("Avvio server web su porta 5002...")
p = subprocess.Popen([sys.executable, 'web_app.py', '--port', '5002', '--host', '127.0.0.1'], 
                     cwd=os.path.dirname(os.path.abspath(__file__)))

try:
    time.sleep(3)
    print('Server avviato, test API...')
    
    # Test my_ip
    resp = urllib.request.urlopen('http://127.0.0.1:5002/api/my_ip')
    print('my_ip:', json.load(resp))
    
    # Avvia scansione
    req = urllib.request.Request(
        'http://127.0.0.1:5002/api/scan',
        data=json.dumps({'network': '192.168.1.0/24', 'timeout': 500, 'detect_roborock': True}).encode(),
        headers={'Content-Type': 'application/json'},
        method='POST'
    )
    resp = urllib.request.urlopen(req)
    job = json.load(resp)
    print('Job:', job)
    job_id = job['job_id']
    
    # Poll per risultati
    for i in range(20):
        time.sleep(1)
        resp = urllib.request.urlopen('http://127.0.0.1:5002/api/scan/' + job_id)
        j = json.load(resp)
        roborock_count = sum(1 for d in j.get('devices', []) if d.get('is_roborock'))
        print(f'  {i+1}s: status={j.get("status")}, count={j.get("count")}, roborock={roborock_count}')
        if j.get('status') in ('completed', 'error'):
            if j.get('status') == 'completed':
                for d in j.get('devices', []):
                    if d.get('is_roborock'):
                        print(f'    🤖 ROBOROCK: {d["ip"]} - {d["mac"]} - {d["vendor"]}')
            break
    
finally:
    p.terminate()
    print('Test completato')