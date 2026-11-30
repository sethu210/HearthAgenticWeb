"""Launch a neuro-san server bound to 127.0.0.1 only (PLT-SEC-010).

neuro-san 0.7.27 binds its HTTP socket on all interfaces and has no host setting.
This launcher wraps tornado.netutil.bind_sockets so the address defaults to the
loopback host, then runs neuro-san's own entry point unchanged. neuro-san itself is
not modified.

Usage: python -m common.ns_server   (port etc. come from AGENT_* env vars)
"""

from __future__ import annotations

import os
import sys

import tornado.netutil

BIND_HOST = os.environ.get("NS_BIND_HOST", "127.0.0.1")
_original_bind_sockets = tornado.netutil.bind_sockets


def _loopback_bind_sockets(port, address=None, *args, **kwargs):
    return _original_bind_sockets(port, address or BIND_HOST, *args, **kwargs)


def main() -> None:
    tornado.netutil.bind_sockets = _loopback_bind_sockets
    # Imported after patching so http_server sees the wrapped function.
    from neuro_san.service.main_loop.server_main_loop import ServerMainLoop
    from neuro_san.service.main_loop.worker_supervisor import WorkerSupervisor

    exit_code = WorkerSupervisor.run()
    if exit_code >= 0:
        sys.exit(exit_code)
    ServerMainLoop().main_loop()


if __name__ == "__main__":
    main()
