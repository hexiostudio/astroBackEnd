"""Passenger can import the app in one process and fork workers that serve it."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_import_starts_no_background_threads():
    # Threads do not survive fork, so any thread started at import is dead in the worker.
    code = 'import threading, passenger_wsgi; print(threading.active_count())'
    result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert result.stdout.strip() == '1', result.stdout + result.stderr


def test_wsgi_entry_point_answers_a_request():
    code = (
        'from wsgiref.util import setup_testing_defaults\n'
        'from passenger_wsgi import application\n'
        "env = {'PATH_INFO': '/api/v1'}\n"
        'setup_testing_defaults(env)\n'
        'status = []\n'
        "body = b''.join(application(env, lambda s, h, e=None: status.append(s)))\n"
        'print(status[0], body.decode())\n'
    )
    result = subprocess.run([sys.executable, '-c', code], cwd=ROOT, capture_output=True, text=True, timeout=60)
    assert result.stdout.startswith('200 OK'), result.stdout + result.stderr
