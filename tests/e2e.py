"""Run with python3 tests/e2e.py /path/to/transfuse."""
import concurrent.futures
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request


def environment(home):
    return dict(os.environ, HOME=str(home), CODEX_HOME=str(home / ".codex"),
               CLAUDE_CONFIG_DIR=str(home / ".claude"))


def cli(home, *args):
    return subprocess.check_output([exe, *args], env=environment(home), text=True, timeout=15)


def get(path, token):
    request = urllib.request.Request(url + "/api/v1/" + path,
                                     headers={"Authorization": "Bearer " + token})
    return urllib.request.urlopen(request, timeout=8)


def exercise(root, code):
    a, b = root / "a", root / "b"
    cli(a, "login", url, "--name", "a", "--code", code)
    invite = json.loads(cli(a, "machines", "invite", "--role", "node"))["code"]
    cli(b, "login", url, "--name", "b", "--code", invite)
    first = json.loads((a / ".config/transfuse/credentials").read_text())
    cli(a, "sync")
    cursor = json.loads(cli(a, "status", "--json"))["last_seq"]
    approvals = get(f"events?since={cursor}", first["auth"]["token"])
    pairing = subprocess.Popen([exe, "login", url, "--name", "third"], env=environment(root / "third"),
                               stdout=subprocess.PIPE, text=True)
    try:
        pair_code = pairing.stdout.readline().strip().split()[-1]
        with approvals:
            event = [approvals.readline().decode().strip() for _ in range(3)]
            assert "event: pair" in event and pair_code in "".join(event)
        cli(a, "machines", "approve", pair_code)
        assert pairing.wait(timeout=8) == 0
    finally:
        if pairing.poll() is None:
            pairing.terminate()
            pairing.wait(timeout=5)
    cli(b, "sync")
    session = json.loads((b / ".config/transfuse/credentials").read_text())
    token = session["auth"]["token"]
    seq = json.loads(cli(b, "status", "--json"))["last_seq"]
    src = root / "demo"
    src.mkdir()
    (src / "SKILL.md").write_text("test")
    with get(f"events?since={seq}", token) as events, concurrent.futures.ThreadPoolExecutor() as pool:
        future = pool.submit(get, f"sync/changes?since={seq}&wait=5", token)
        time.sleep(0.2)
        cli(a, "publish", str(src))
        with future.result() as response:
            changes = json.load(response)
            assert changes[0]["entity_id"] == "demo"
        lines = [events.readline().decode().strip() for _ in range(3)]
        assert f"id: {changes[0]['seq']}" in lines, lines
        cli(b, "sync")
        cli(b, "enable", "demo")
        assert (b / ".agents/skills/demo/SKILL.md").read_text() == "test"
        assert not (a / ".agents/skills/demo").exists()
        cli(b, "disable", "demo")
        assert not (b / ".agents/skills/demo").exists()
        watcher = subprocess.Popen([exe, "sync", "--watch"], env=environment(b),
                                   stderr=subprocess.PIPE, text=True)
        try:
            time.sleep(0.5)
            editor = root / "editor"
            editor.write_text('#!/bin/sh\nprintf "shared" > "$1"\n')
            editor.chmod(0o700)
            subprocess.run([exe, "agents", "edit-base"], env=dict(environment(a), EDITOR=str(editor)),
                           check=True, timeout=8)
            for _ in range(60):
                if "shared" in (b / ".codex/AGENTS.md").read_text():
                    break
                time.sleep(0.1)
            else:
                raise AssertionError("Watcher missed base edit")
            cli(a, "machines", "revoke", "b")
            assert watcher.wait(timeout=5) == 1
            assert "401" in watcher.stderr.read()
        finally:
            if watcher.poll() is None:
                watcher.terminate()
                watcher.wait(timeout=5)
        events.read()  # A revoked stream must reach EOF before the socket timeout.
    try:
        get("snapshot", token)
        raise AssertionError("Revoked client could read snapshot")
    except urllib.error.HTTPError as error:
        assert error.code == 401


exe = str(Path(sys.argv[1]).resolve())
with tempfile.TemporaryDirectory() as temp:
    root = Path(temp)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        bind = f"127.0.0.1:{sock.getsockname()[1]}"
    url = "http://" + bind
    hub = subprocess.Popen([exe, "serve", "--bind", bind, "--data", root / "data"],
                           stdout=subprocess.PIPE, text=True)
    try:
        code = hub.stdout.readline().strip().split()[-1]
        time.sleep(0.15)
        exercise(root, code)
        print("HTTP, SSE and CLI test passed")
    finally:
        hub.terminate()
        hub.wait(timeout=5)
