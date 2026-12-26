"""Run with python3 tests/e2e.py /path/to/transfuse."""
import concurrent.futures
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request


def environment(home):
    return dict(os.environ, HOME=str(home), CODEX_HOME=str(home / ".codex"),
               CLAUDE_CONFIG_DIR=str(home / ".claude"))


def cli(home, *args):
    return subprocess.check_output([exe, *args], env=environment(home), text=True, timeout=15)


def get(path, token, **headers):
    request = urllib.request.Request(url + "/api/v1/" + path,
                                     headers={"Authorization": "Bearer " + token, **headers})
    return urllib.request.urlopen(request, timeout=8)


def post(path, token, data, status=200):
    req = urllib.request.Request(url + "/api/v1/" + path, json.dumps(data).encode(),
                                 {"Authorization": "Bearer " + token, "Content-Type": "application/json"})
    try:
        with urllib.request.urlopen(req, timeout=8) as response:
            assert response.status == status
            return json.load(response)
    except urllib.error.HTTPError as error:
        assert error.code == status, (path, error.code, error.read())
        return json.load(error)


def event(stream, kind, op):
    fields = {}
    while True:
        line = stream.readline()
        assert line, "Unexpected end of event stream"
        if not line.strip() and "data" in fields:
            break
        if b":" in line:
            key, value = line.decode().split(":", 1)
            fields[key] = value.strip()
    data = json.loads(fields["data"])
    assert fields["event"] == kind and data["op"] == op, data
    assert int(fields["id"]) == data["seq"]
    return data


def rejected(home, *args, editor="false"):
    result = subprocess.run([exe, *args], env=dict(environment(home), EDITOR=editor),
                            text=True, capture_output=True, timeout=8)
    assert result.returncode == 1, (args, result)
    return result.stderr


def catalog_and_pairing(a, b, full, node):
    before = json.load(get("snapshot", full))["seq"]
    pair = post("pair/start", "", {"name": "denied", "os": "linux", "arch": "arm64"})
    with get("events", full, **{"Last-Event-ID": str(before)}) as stream:
        pending = event(stream, "pair", "pending")
        assert pending["entity_id"] == pair["code"]
        cli(a, "machines", "deny", pair["code"])
        denied = event(stream, "pair", "denied")
        assert denied["entity_id"] == pair["code"]
    with get(f"events?since={pending['seq']}", full, **{"Last-Event-ID": "0"}) as stream:
        assert event(stream, "pair", "denied") == denied
    assert json.load(get("snapshot", full))["pending_pairs"] == []
    for kind in ("upstream", "claude_plugin"):
        post("skills", full, {"slug": kind, "kind": kind, "title": "Title " + kind})
    changes = json.load(get(f"sync/changes?since={before}", node))
    assert [change["entity_kind"] for change in changes] == ["skill", "skill"]
    machines = {m["display_name"]: m for m in json.loads(cli(a, "machines", "list"))}
    assert machines["b"]["last_seq"] == changes[-1]["seq"]
    for name in ("a", "b"):
        machine = machines[name]
        assert set(machine) == {"machine_id", "display_name", "os", "arch", "role",
                                "created_at", "last_seen_at", "last_seq"}
        assert machine["os"] and machine["arch"] and machine["machine_id"]
        assert machine["last_seen_at"] >= machine["created_at"] > 0
    skills = json.load(get("snapshot", node))["skills"]
    assert {s["slug"] for s in skills} == {"upstream", "claude_plugin"}
    for skill in skills:
        assert skill["title"] == "Title " + skill["kind"]
        assert skill["rev"] == 0 and skill["manifest"] == "[]"
    cli(b, "sync")
    cli(b, "enable", "upstream", "claude_plugin")
    assert len(json.loads(cli(b, "list", "--enabled", "--json"))) == 2
    for skill in skills:
        assert not (b / ".agents/skills" / skill["slug"]).exists()


class TestHub(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args):
        pass

    def do_POST(self):
        self.send_error(503)

    do_PUT = do_POST

    def do_GET(self):
        if self.path.startswith("/api/v1/events?"):
            self.server.streams += 1
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Connection", "close")
            self.end_headers()
            self.wfile.write(b"id: 1\ndata: first\n\nid: 2\ndata: second\n\n")
            self.server.stop.wait(8)
        elif self.path == "/api/v1/snapshot":
            seq = self.server.snapshots
            self.server.snapshots += 1
            body = json.dumps(dict(seq=seq, rev=seq, text=f"edit {seq}", skills=[], toggles=[],
                                   pending_pairs=[], conflicts=[])).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_error(404)


def persistent_stream(root, test_hub, test_url):
    home = root / "watch"
    config = home / ".config/transfuse"
    config.mkdir(parents=True)
    (config / "credentials").write_text(json.dumps(dict(
        url=test_url, auth=dict(machine_id="test", role="node", token="test"))))
    watcher = subprocess.Popen([exe, "sync", "--watch"], env=environment(home), stderr=subprocess.PIPE)
    try:
        target = home / ".codex/AGENTS.md"
        for _ in range(60):
            if target.exists() and "edit 2" in target.read_text():
                break
            time.sleep(0.1)
        else:
            raise AssertionError("Watcher missed a buffered SSE event")
        assert test_hub.streams == 1 and test_hub.snapshots == 3
    finally:
        watcher.terminate()
        watcher.wait(timeout=5)
        test_hub.stop.set()


def edits_and_outbox(root, a, full, test_url):
    editor = root / "write"
    editor.write_text('#!/bin/sh\n[ "$1" = --wait ] || exit 1\nprintf "%s\\n" "$2" > "$3"\n')
    editor.chmod(0o700)

    def edit(value, *args):
        subprocess.run([exe, *args], env=dict(environment(a), EDITOR=f"{editor} --wait {value}"),
                       check=True, timeout=8, capture_output=True)

    (a / ".cursor").mkdir()
    edit("local", "edit-local")
    for agent, path in [("cursor", ".cursor/rules/transfuse.mdc"), ("codex", ".codex/AGENTS.md")]:
        effective = cli(a, "agents", "show", "--effective", "--agent", agent)
        assert effective == (a / path).read_text() and "transfuse:managed" in effective
        assert effective.startswith("---\nalwaysApply: true\n---\n") == (agent == "cursor")
    assert "Unknown agent" in rejected(a, "agents", "show", "--effective", "--agent", "missing")

    credentials = a / ".config/transfuse/credentials"
    session = credentials.read_text()
    initial = json.load(get("snapshot", full))
    credentials.write_text(json.dumps(dict(json.loads(session), url=test_url)))
    try:
        edit("first", "agents", "edit-base")
        cli(a, "enable", "upstream")
        old = json.loads(cli(a, "outbox"))
        edit("second", "agents", "edit-base")
        cli(a, "disable", "upstream")
        cli(a, "outbox", "clear")
        new = json.loads(cli(a, "outbox", "list"))
        assert len(old) == len(new) == 2
        assert all(x["idem"] != y["idem"] for x, y in zip(old, new))
        assert json.loads(new[0]["body"]) == {"base_rev": initial["rev"], "text": "second\n"}
        toggle = json.loads(new[1]["body"])
        assert not toggle["enabled"] and toggle["client_seq"] > json.loads(old[1]["body"])["client_seq"]
    finally:
        credentials.write_text(session)
    cli(a, "sync")
    snapshot = json.load(get("snapshot", full))
    assert snapshot["rev"] == initial["rev"] + 1 and snapshot["text"] == "second\n"
    assert not snapshot["conflicts"] and not json.loads(cli(a, "outbox"))
    assert snapshot["toggles"][0]["client_seq"] == toggle["client_seq"]

    doc = "docs/agents-base/revs"
    post(doc, full, {"text": "theirs\n", "base_rev": snapshot["rev"]})
    cid = post(doc, full, {"text": "ours\n", "base_rev": snapshot["rev"]}, 409)["conflict_id"]
    conflict, = json.loads(cli(a, "conflicts"))
    detail = json.loads(conflict["detail_json"])
    assert detail["base_text"] == "second\n" and detail["theirs_text"] == "theirs\n"
    for flags in [(), ("--bad",), ("--ours", "--edit")]:
        assert "--theirs" in rejected(a, "resolve", cid, *flags)
    assert "No open conflict" in rejected(a, "resolve", "missing", "--edit")
    capture = root / "capture"
    capture.write_text('#!/bin/sh\ncp "$1" "$1.captured"\n')
    capture.chmod(0o700)
    assert "conflict markers" in rejected(a, "resolve", cid, "--edit", editor=str(capture))
    captured, = credentials.parent.glob("*.captured")
    assert captured.read_text() == detail["merged_text"]
    assert "<<<<<<< ours\nours\n||||||| base\nsecond\n=======\ntheirs\n>>>>>>> theirs" in captured.read_text()
    edit("resolved", "resolve", cid, "--edit")
    assert json.load(get("snapshot", full))["text"] == "resolved\n"
    assert "No open conflict" in rejected(a, "resolve", cid, "--edit")

    # The hub has a new skill that this client has not seen yet.
    post("skills", full, {"slug": "duplicate"})
    duplicate = root / "duplicate"
    duplicate.mkdir()
    (duplicate / "SKILL.md").write_text("duplicate")
    assert "outbox list" in rejected(a, "publish", str(duplicate))
    failed, = json.loads(cli(a, "outbox"))
    assert failed["error"].startswith("409") and failed["path"] == "/skills"
    edit("after-error", "agents", "edit-base")
    assert json.load(get("snapshot", full))["text"] == "after-error\n"
    cli(a, "outbox", "clear")
    assert not json.loads(cli(a, "outbox"))


def exercise(root, code):
    a, b = root / "a", root / "b"
    cli(a, "login", url, "--name", "a", "--code", code)
    for ttl in ("30s", "10m", "1h", "60"):
        invite = json.loads(cli(a, "machines", "invite", "--role", "node", "--ttl", ttl))["code"]
    assert "TTL" in rejected(a, "machines", "invite", "--ttl", "25h")
    cli(b, "login", url, "--name", "b", "--code", invite)
    first = json.loads((a / ".config/transfuse/credentials").read_text())
    cli(a, "sync")
    cursor = json.loads(cli(a, "status", "--json"))["last_seq"]
    full = first["auth"]["token"]
    token = json.loads((b / ".config/transfuse/credentials").read_text())["auth"]["token"]
    approvals = get(f"events?since={cursor}", full)
    pairing = subprocess.Popen([exe, "login", url, "--name", "third"], env=environment(root / "third"),
                               stdout=subprocess.PIPE, text=True)
    try:
        pair_code = pairing.stdout.readline().strip().split()[-1]
        with approvals:
            assert event(approvals, "pair", "pending")["entity_id"] == pair_code
            pending, = json.load(get("snapshot", full))["pending_pairs"]
            assert pending["code"] == pair_code and pending["display_name"] == "third"
            assert pending["pair_id"] and pending["os"] and pending["arch"]
            assert pending["expires_at"] > pending["created_at"]
            assert "poll_secret_hash" not in pending
            assert json.load(get("snapshot", token))["pending_pairs"] == []
            cli(a, "machines", "approve", pair_code)
            assert event(approvals, "pair", "approved")["entity_id"] == pair_code
        assert pairing.wait(timeout=8) == 0
    finally:
        if pairing.poll() is None:
            pairing.terminate()
            pairing.wait(timeout=5)
    cli(b, "sync")
    catalog_and_pairing(a, b, full, token)
    cli(a, "sync")
    with ThreadingHTTPServer(("127.0.0.1", 0), TestHub) as test_hub:
        test_hub.snapshots = test_hub.streams = 0
        test_hub.stop = threading.Event()
        test_url = f"http://127.0.0.1:{test_hub.server_port}"
        threading.Thread(target=test_hub.serve_forever, daemon=True).start()
        try:
            persistent_stream(root, test_hub, test_url)
            edits_and_outbox(root, a, full, test_url)
        finally:
            test_hub.shutdown()
    cli(b, "sync")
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
