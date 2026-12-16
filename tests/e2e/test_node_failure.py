import os
import subprocess

from conftest import up_nodes, wait_until


def test_node_failure_heals(user):
    body = os.urandom(5 * 1024 * 1024)
    file_id = user.upload("heal.bin", body)["file_id"]
    subprocess.run(["docker", "compose", "stop", "storage-2"], check=True)
    try:
        assert user.download(file_id) == body
        wait_until(
            lambda: all(
                set(c["replicas"]) == {"storage-0", "storage-1"}
                for c in user.chunks(file_id)
            ),
            90,
        )
        assert user.download(file_id) == body
    finally:
        subprocess.run(["docker", "compose", "start", "storage-2"], check=True)
        wait_until(lambda: "storage-2" in up_nodes(), 45)


def test_download_survives_chaos(user):
    from pathlib import Path

    import httpx

    token = dict(line.split('=', 1) for line in Path('.env').read_text().splitlines() if '=' in line)['INTERNAL_TOKEN']
    headers = {'X-Internal-Token': token}
    body = os.urandom(3 * 1024 * 1024)
    file_id = user.upload('chaos.bin', body)['file_id']
    url = 'http://127.0.0.1:8010/chaos'
    httpx.post(url + '/error-rate', json={'rate': 1}, headers=headers).raise_for_status()
    try:
        assert user.download(file_id) == body
    finally:
        httpx.delete(url, headers=headers).raise_for_status()
