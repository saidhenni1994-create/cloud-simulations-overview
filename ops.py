"""Local service and log triage CLI for synthetic on-call incidents."""
import argparse
import json
import os
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path


def summarize(lines):
    statuses = Counter()
    upstream_errors = Counter()
    invalid = 0
    for line in lines:
        try:
            entry = json.loads(line)
            status = entry["status"]
            upstream = entry["upstream"]
            if type(status) is not int or not 100 <= status <= 599 or not isinstance(upstream, str):
                raise ValueError("Invalid fields")
        except (ValueError, TypeError, KeyError):
            invalid += 1
            continue
        statuses[status] += 1
        if status >= 500:
            upstream_errors[upstream] += 1
    return {"requests": sum(statuses.values()), "statuses": dict(statuses),
            "upstream_errors": dict(upstream_errors), "invalid_records": invalid}


class HealthHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        status = 404
        if self.path == "/livez":
            status = 200
        if self.path in {"/readyz", "/"}:
            status = 503 if os.environ.get("SIMULATE_DEPENDENCY_FAILURE") == "1" else 200
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(json.dumps({"status": status}).encode())

    def log_request(self, code="-", size="-"):
        print(json.dumps({"status": int(code), "upstream": "inventory"}), flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--port", type=int, default=8000)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--analyze", type=Path)
    args = parser.parse_args()
    if args.analyze:
        with args.analyze.open() as records:
            print(json.dumps(summarize(records), indent=2))
    else:
        with ThreadingHTTPServer((args.host, args.port), HealthHandler) as server:
            server.serve_forever()


if __name__ == "__main__":
    main()
