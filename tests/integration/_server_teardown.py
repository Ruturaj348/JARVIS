"""Helper: stop a test server without aborting in-flight client connections.

``daemon_threads=True`` abandons handler threads at ``server_close()``,
which closes a connection mid-response and surfaces to the client as
WinError 10053. Draining briefly lets the in-flight replies flush.
Shared by the tests that start their own ThreadingHTTPServer.
"""
from __future__ import annotations

import time


def shutdown_server(server) -> None:
    server.shutdown()
    time.sleep(0.1)
    server.server_close()