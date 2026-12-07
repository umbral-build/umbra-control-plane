#!/usr/bin/env python3
"""Serve vendored npm tarballs as the private registry, on loopback only.

The private repositories' .npmrc points their scopes at https://localhost:4874/.
A public runner cannot reach that registry, so this serves the tarballs fetched
from the private vendor repository at the same URL, with a throwaway
certificate the caller trusts through NODE_EXTRA_CA_CERTS. pnpm still checks
every tarball against the lockfile's integrity, so the source tree, its
.npmrc and its lockfile stay exactly as committed.

Usage: npm-vendor-serve.py <tarball-root> <cert.pem> <key.pem> [port]
Nothing is logged: request paths name private packages.
"""
import http.server
import ssl
import sys
from functools import partial


class Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def list_directory(self, path):
        self.send_error(404)


def main() -> None:
    root, cert, key = sys.argv[1:4]
    port = int(sys.argv[4]) if len(sys.argv) > 4 else 4874
    server = http.server.ThreadingHTTPServer(("127.0.0.1", port), partial(Quiet, directory=root))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(cert, key)
    server.socket = context.wrap_socket(server.socket, server_side=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
