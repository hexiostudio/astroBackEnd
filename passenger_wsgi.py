"""cPanel Setup Python App entry point.

Startup file: passenger_wsgi.py
Entry point: application

Replace the CloudLinux starter file with this file. Do not leave the generated
loader in place; it can import passenger_wsgi.py from itself and crash.
"""

import os
import sys
import threading
import traceback

ROOT = os.path.dirname(os.path.abspath(__file__))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)
os.chdir(ROOT)

LOG_PATH = os.path.join(ROOT, 'passenger_error.log')


def _write_error(exc: BaseException) -> str:
    text = ''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as handle:
            handle.write(text + '\n')
    except OSError:
        pass
    sys.stderr.write(text + '\n')
    return text


try:
    from a2wsgi import ASGIMiddleware

    from app.db import engine
    from app.main import app, ensure_ready

    # Passenger may skip FastAPI lifespan, so create tables and seed guides here.
    ensure_ready()
    engine.dispose()  # forked workers must open their own database connections

    _bridge = None
    _bridge_pid = None
    _bridge_lock = threading.Lock()

    def application(environ, start_response):
        # ASGIMiddleware starts a thread, and threads do not survive fork. Build it
        # inside the process that serves the request, or every request hangs.
        global _bridge, _bridge_pid
        if _bridge_pid != os.getpid():
            with _bridge_lock:
                if _bridge_pid != os.getpid():
                    _bridge = ASGIMiddleware(app)
                    _bridge_pid = os.getpid()
        return _bridge(environ, start_response)

except Exception as exc:
    error_text = _write_error(exc)

    def application(environ, start_response):  # noqa: N802
        body = ('Astro API failed to start.\n\n' + error_text).encode('utf-8', 'replace')
        start_response(
            '500 Internal Server Error',
            [('Content-Type', 'text/plain; charset=utf-8'), ('Content-Length', str(len(body)))],
        )
        return [body]
