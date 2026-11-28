import subprocess
import time
import urllib.request
import json
import sys
import os

print("Avvio server web su porta 5001...")
p = subprocess.Popen([sys.executable, 'web_app.py', '--port', '5001', '--host', '127.0.0.1'], 
                     cwd=os.path.dirname(os.path.abspath(__file__)))

try:
    time.sleep(3)
    print("Test API /api/my_ip...")
    resp = urllib.request.urlopen('http://127.0.0.1:5001/api/my_ip')
    data = json.load(resp)
    print(f"Risposta: {data}")
    
    print("Test API /api/scan (POST)...")
    req = urllib.request.Request(
        'http://127.0.0.1:5001/api/scan',
        data=json.dumps({"network": "10.2.0.0/24", "timeout": 500}).encode(),
        headers={'Content-Type': 'application/json'},
        method='POST'
    )
    resp = urllib.request.urlopen(req)
    data = json.load(resp)
    print(f"Job ID: {data}")
    job_id = data.get('job_id')
    
    if job_id:
        print(f"Polling job {job_id}...")
        for i in range(30):
            time.sleep(1)
            resp = urllib.request.urlopen(f'http://127.0.0.1:5001/api/scan/{job_id}')
            job = json.load(resp)
            print(f"  Status: {job.get('status')}, Count: {job.get('count', 0)}")
            if job.get('status') in ('completed', 'error'):
                if job.get('status') == 'completed':
                    print(f"Dispositivi trovati: {job.get('count')}")
                    for d in job.get('devices', [])[:5]:
                        print(f"  {d['ip']} - {d['mac']} - {d['vendor']} - {d['hostname']} - {d['ping']}")
                else:
                    print(f"Errore: {job.get('error')}")
                break
    
finally:
    p.terminate()
    print("Server terminato")