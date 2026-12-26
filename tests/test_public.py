"""Regression tests for starting from just the public sources and demo data."""

import os
import shutil
import subprocess
import sys
from pathlib import Path


def test_public_checkout(tmp_path):
    root = Path(__file__).resolve().parents[1]
    for folder, pattern in (("server", "*.py"), ("data", "demo-exams.json")):
        (tmp_path / folder).mkdir()
        for src in (root / folder).glob(pattern):
            shutil.copyfile(src, tmp_path / folder / src.name)
    env = {
        "HOME": str(tmp_path),
        "PATH": os.environ["PATH"],
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    subprocess.run(
        [
            sys.executable,
            "-c",
            """
from fastapi.testclient import TestClient
from server import main, plan_auth, core
assert core.DEMO and plan_auth._HOME.name == 'Speakday Demo'
c = TestClient(main.app)
def post(url, **kw):
    r = c.post('/api/'+url,json=kw)
    r.raise_for_status()
    return r.json()
d = c.get('/api/dashboard').json()
assert d['demo'] and d['number'] == 1 and d['imported']==dict(baseline=0,set_start=0,errors=0)
assert c.get('/api/source/1').status_code == 404 and c.get('/api/books').json()==[]
assert 'local-01' in c.get('/api/exam/list').text
post('setup',baseline=0, set_start=0)
batch = post('study/start')
assert len(batch['entries']) == 10
for x in batch['entries']:
    batch=post('study/1/answer', revision=batch['revision'], number=x['number'],answer=x['en'])
batch=post('study/1/grade',revision=batch['revision'],engine='reference')
assert len(batch['results']) == 10 and batch['practice']['total'] == 20
assert not (core.ROOT/'.local').exists() and not plan_auth._HOME.exists()
""",
        ],
        cwd=tmp_path,
        env=env,
        check=True,
    )
