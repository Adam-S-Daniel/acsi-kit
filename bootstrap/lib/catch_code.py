#!/usr/bin/env python3
"""catch_code.py <code file> <port file>: catch one GitHub App manifest redirect.

Used by create-apps.sh, which passes this run's state on stdin. Listens on
127.0.0.1 only, on an ephemeral port that it writes to <port file>. It accepts
one request: GET / with that state and a code of the manifest code's shape. It
writes the code to <code file> (mode 0600), answers a static page and exits.
Every other request gets 404 and it keeps listening. It logs no request. It
also exits when the script that started it is gone. Standard library only.
"""
import hmac
import http.server
import os
import re
import sys
import threading
import urllib.parse

CODE_RE = re.compile(r"[A-Za-z0-9_-]{1,100}")
DONE = (b'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>Done</title></head>'
        b"<body><p>Done, go back to the terminal.</p></body></html>\n")


def write_file(path, text):
    """Atomically, readable by this user only."""
    tmp = path + ".tmp"
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="ascii") as f:
        f.write(text)
    os.replace(tmp, path)


def main():
    code_file, port_file = sys.argv[1:3]
    state = sys.stdin.readline().strip().encode("utf-8")
    if not state:
        sys.exit("no state on stdin")
    parent = os.getppid()
    lock = threading.Lock()
    taken = []

    class Handler(http.server.BaseHTTPRequestHandler):
        timeout = 10  # an idle connection (a browser's preconnect) is dropped

        def log_message(self, *args):
            pass

        def reply(self, status, body):
            self.send_response(status)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):
            url = urllib.parse.urlsplit(self.path)
            query = urllib.parse.parse_qs(url.query)
            got, code = query.get("state", []), query.get("code", [])
            if not (url.path == "/" and len(got) == 1 and len(code) == 1
                    and hmac.compare_digest(got[0].encode("utf-8"), state)
                    and CODE_RE.fullmatch(code[0])):
                return self.reply(404, b"Not found\n")
            with lock:
                if taken:
                    return self.reply(404, b"Not found\n")
                taken.append(True)
            write_file(code_file, code[0])
            self.reply(200, DONE)
            self.wfile.flush()
            threading.Thread(target=self.server.shutdown).start()

    class Server(http.server.ThreadingHTTPServer):
        def service_actions(self):
            if os.getppid() != parent:
                os._exit(0)

        def handle_error(self, request, client_address):
            pass

    with Server(("127.0.0.1", 0), Handler) as server:
        write_file(port_file, str(server.server_address[1]))
        server.serve_forever(poll_interval=0.2)


main()
