#!/usr/bin/env python3
import hashlib
import os
import secrets
import subprocess
import time

import httpx


def main():
    forwards = []
    try:
        for service, port in [('auth', 18001), ('metadata', 18002)]:
            forwards.append(subprocess.Popen(['kubectl', '-n', 'dfs', 'port-forward', 'svc/'+service, str(port)+':8000'], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL))
        deadline = time.monotonic() + 60
        while True:
            try:
                response = httpx.post('http://127.0.0.1:18001/auth/register', json={'name':'Smoke test', 'email':secrets.token_hex(12)+'@example.com', 'password':secrets.token_hex(16)}, timeout=5)
                response.raise_for_status()
                break
            except httpx.HTTPError:
                if time.monotonic() >= deadline:
                    raise
                time.sleep(2)
        token = response.json()['data']['token']
        body = os.urandom(3 * 1024 * 1024)
        with httpx.Client(base_url='http://127.0.0.1:18002', headers={'Authorization':'Bearer '+token}, timeout=60) as client:
            while True:
                response = client.post('/files', files={'file':('smoke.bin', body)})
                if response.status_code == 201:
                    break
                if time.monotonic() >= deadline:
                    response.raise_for_status()
                    raise RuntimeError('upload did not return 201')
                time.sleep(2)
            file_id = response.json()['data']['file_id']
            downloaded = client.get('/files/'+str(file_id)+'/download').raise_for_status().content
        if hashlib.sha256(body).digest() != hashlib.sha256(downloaded).digest():
            raise RuntimeError('download hash mismatch')
        print('Smoke test passed')
    finally:
        for process in forwards:
            process.terminate()
        for process in forwards:
            process.wait(timeout=10)


if __name__ == '__main__':
    main()
