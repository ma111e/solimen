#!/usr/bin/env python3
"""Render a page in solimen and save the result to files.

Usage:
  python3 solimen.py fetch URL [--wait SEL ...] [--fail SEL ...]
                               [--format FMT ...] [--out DIR] [--no-start]
  python3 solimen.py status
  python3 solimen.py start
  python3 solimen.py stop

Output files go to a fresh directory (or --out) and only a short summary is
printed, so a large page never lands in the caller's context in one piece.

Environment:
  SOLIMEN_URL    server base URL           (default http://127.0.0.1:5011)
  SOLIMEN_IMAGE  image used by `start`     (default ghcr.io/ma111e/solimen:latest)
"""

import argparse
import base64
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request

SERVER = os.environ.get("SOLIMEN_URL", "http://127.0.0.1:5011").rstrip("/")
IMAGE = os.environ.get("SOLIMEN_IMAGE", "ghcr.io/ma111e/solimen:latest")
CONTAINER = "solimen-skill"

# Response field -> file extension, and whether the field is base64 bytes.
OUTPUTS = {
    "markdown": ("md", False),
    "html": ("html", False),
    "pdf": ("pdf", True),
    "pdf_simplified": ("simplified.pdf", True),
}


def health():
    """Return (reachable, connected)."""
    try:
        with urllib.request.urlopen(SERVER + "/health", timeout=3) as r:
            return True, json.load(r).get("connected", False)
    except urllib.error.HTTPError as e:  # 503 = up but no browser connected yet
        try:
            return True, json.load(e).get("connected", False)
        except Exception:
            return True, False
    except Exception:
        return False, False


def is_local(url):
    host = urllib.parse.urlparse(url).hostname or ""
    return host in ("127.0.0.1", "localhost", "::1")


def start():
    reachable, connected = health()
    if connected:
        print(f"solimen already running at {SERVER}")
        return 0
    if not reachable:
        if not is_local(SERVER):
            sys.exit(f"error: {SERVER} is not reachable and is not local, so it can't be started from here")
        if not shutil.which("docker"):
            sys.exit("error: solimen is not running and docker is not installed; start solimen yourself")
        port = urllib.parse.urlparse(SERVER).port or 5011
        exists = subprocess.run(
            ["docker", "container", "inspect", CONTAINER],
            capture_output=True,
        ).returncode == 0
        if exists:
            cmd = ["docker", "start", CONTAINER]
        else:
            # Publish on loopback only: the API is unauthenticated and fetches any URL.
            cmd = ["docker", "run", "-d", "--name", CONTAINER,
                   "-p", f"127.0.0.1:{port}:{port}",
                   "-e", f"SOLIMEN_PORT={port}",
                   "--shm-size=512m", IMAGE]
        print(f"starting solimen: {' '.join(cmd)}", file=sys.stderr)
        res = subprocess.run(cmd, capture_output=True, text=True)
        if res.returncode != 0:
            sys.exit(f"error: docker failed: {res.stderr.strip()}")
    deadline = time.time() + 90
    while time.time() < deadline:
        if health()[1]:
            print(f"solimen ready at {SERVER}")
            return 0
        time.sleep(2)
    sys.exit(f"error: solimen did not become healthy within 90s (check: docker logs {CONTAINER})")


def stop():
    res = subprocess.run(["docker", "stop", CONTAINER], capture_output=True, text=True)
    if res.returncode != 0:
        print(f"nothing to stop: {res.stderr.strip()}")
    else:
        print(f"stopped container {CONTAINER} (restart it with: start)")
    return 0


def status():
    reachable, connected = health()
    state = "ready" if connected else ("up, browser not connected" if reachable else "not running")
    print(f"{SERVER}: {state}")
    return 0 if connected else 1


def slug(url):
    p = urllib.parse.urlparse(url)
    s = re.sub(r"[^A-Za-z0-9]+", "-", (p.hostname or "") + p.path).strip("-")
    return s[:60] or "page"


def fetch(args):
    if not health()[1]:
        if args.no_start:
            sys.exit(f"error: solimen is not ready at {SERVER}")
        start()

    formats = args.format or ["markdown"]
    body = {"url": args.url, "formats": formats,
            "triggers": {"loaded": args.wait or [], "failed": args.fail or []}}
    req = urllib.request.Request(
        SERVER + "/scrape", data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json"}, method="POST")
    t0 = time.time()
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            resp = json.load(r)
    except urllib.error.HTTPError as e:
        try:
            msg = json.load(e).get("error", "")
        except Exception:
            msg = e.reason
        if "timed out" in msg and args.wait:
            msg += f"\nhint: no element matched every --wait selector ({', '.join(args.wait)}) within 30s"
        sys.exit(f"error: HTTP {e.code}: {msg}")
    except Exception as e:
        sys.exit(f"error: {e}")
    elapsed = time.time() - t0

    out = args.out or tempfile.mkdtemp(prefix=f"solimen-{slug(args.url)}-")
    os.makedirs(out, exist_ok=True)
    base = os.path.join(out, slug(args.url))

    print(f"state: {resp.get('state')}   ({elapsed:.1f}s)")
    for field, (ext, binary) in OUTPUTS.items():
        if field not in resp:
            continue
        path = f"{base}.{ext}"
        if binary:
            data = base64.b64decode(resp[field])
            with open(path, "wb") as f:
                f.write(data)
            print(f"{field}: {path}  ({len(data):,} bytes)")
        else:
            text = resp[field]
            with open(path, "w", encoding="utf-8") as f:
                f.write(text)
            words = len(text.split())
            print(f"{field}: {path}  ({len(text):,} chars, {text.count(chr(10)) + 1:,} lines, {words:,} words)")
            if field == "markdown" and words < 80:
                print("warning: very little text; the page may not have rendered yet. "
                      "Retry with --wait on a selector for the content you expect.")
    return 2 if resp.get("state") == "failed" else 0


def main():
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    f = sub.add_parser("fetch", help="render a page and save it")
    f.add_argument("url")
    f.add_argument("--wait", action="append", metavar="SEL",
                   help="CSS selector that must match before export; repeat for several (all must match)")
    f.add_argument("--fail", action="append", metavar="SEL",
                   help="CSS selector that marks the page as failed; repeat for several (all must match)")
    f.add_argument("--format", action="append", choices=["markdown", "html", "pdf", "pdf-simplified"],
                   help="output format; repeat for several (default: markdown)")
    f.add_argument("--out", help="directory to write into (default: a new temp directory)")
    f.add_argument("--no-start", action="store_true", help="don't start solimen if it isn't running")
    sub.add_parser("status", help="check whether solimen is ready")
    sub.add_parser("start", help="start solimen in Docker if it isn't running")
    sub.add_parser("stop", help="stop the Docker container started by `start`")
    args = p.parse_args()
    if args.cmd == "fetch":
        return fetch(args)
    return {"status": status, "start": start, "stop": stop}[args.cmd]()


if __name__ == "__main__":
    sys.exit(main())
