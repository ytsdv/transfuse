"""Run with python3 tests/e2e.py /path/to/transfuse."""
import concurrent.futures
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import io
import plistlib
import xml.etree.ElementTree as ET
import tarfile
import json
import os
from pathlib import Path
import re
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request


os.environ["TRANSFUSE_CREDENTIAL_STORE"] = "file"
APP_VERSION = re.search(
    r'APP_VERSION:\s*str\s*=\s*"([^"]+)"',
    (Path(__file__).resolve().parent.parent / "gui/client/src/version.blood").read_text(encoding="utf-8"),
).group(1)


def environment(home):
    env = dict(os.environ, HOME=str(home), CODEX_HOME=str(home / ".codex"),
               CLAUDE_CONFIG_DIR=str(home / ".claude"))
    env.pop("VISUAL", None)
    env.pop("EDITOR", None)
    return env


def cli(home, *args):
    return subprocess.check_output([exe, *args], env=environment(home), text=True, timeout=15)


def get(path, token, **headers):
    request = urllib.request.Request(url + "/api/v1/" + path,
                                     headers={"Authorization": "Bearer " + token, **headers})
    return urllib.request.urlopen(request, timeout=8)


def post(path, token, data, status=200, method="POST"):
    req = urllib.request.Request(url + "/api/v1/" + path, json.dumps(data).encode(),
                                 {"Authorization": "Bearer " + token, "Content-Type": "application/json"},
                                 method=method)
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
    cancelled = post("pair/start", "", {"name": "cancelled"})
    post("pair/cancel", "", dict(cancelled, poll_secret="wrong"), status=401)
    remaining, = json.load(get("snapshot", full))["pending_pairs"]
    assert remaining["code"] == cancelled["code"]
    post("pair/cancel", "", cancelled)
    assert json.load(get("snapshot", full))["pending_pairs"] == []
    post("pair/poll", "", cancelled, status=403)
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
    assert [change["entity_kind"] for change in changes] == ["pair", "pair", "skill", "skill"]
    machines = {m["display_name"]: m for m in json.loads(cli(a, "machines", "list"))}
    assert machines["b"]["last_seq"] == changes[-1]["seq"]
    for name in ("a", "b"):
        machine = machines[name]
        assert set(machine) == {"machine_id", "display_name", "os", "arch",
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
    # Cross-machine skill management from peer a targeting peer b and all peers.
    cli(a, "sync")
    assert {x["name"] for x in json.loads(cli(a, "list", "--machine", "b", "--enabled", "--json"))} == {
        "upstream", "claude_plugin"
    }
    cli(a, "disable", "upstream", "--machine", "b")
    assert [x["name"] for x in json.loads(cli(a, "list", "--machine", "b", "--enabled", "--json"))] == ["claude_plugin"]
    cli(b, "sync")
    assert [x["name"] for x in json.loads(cli(b, "list", "--enabled", "--json"))] == ["claude_plugin"]
    cli(a, "enable", "upstream", "--machine", "all")
    cli(b, "sync")
    assert {x["name"] for x in json.loads(cli(b, "list", "--enabled", "--json"))} == {"upstream", "claude_plugin"}
    assert [x["name"] for x in json.loads(cli(a, "list", "--enabled", "--json"))] == ["upstream"]
    # Finding 2: remote list --machine reads fresh hub skills + revisions even for an unsynced caller.
    post("skills", full, {"slug": "remote-fresh", "kind": "custom", "title": "Remote Fresh"})
    cli(a, "sync")
    cli(a, "enable", "remote-fresh")
    remote_enabled = json.loads(cli(b, "list", "--machine", "a", "--enabled", "--json"))
    assert {x["name"] for x in remote_enabled} == {"upstream", "remote-fresh"}
    cli(a, "disable", "upstream", "remote-fresh")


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
        url=test_url, auth=dict(machine_id="test", token="test"))))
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
        assert effective == (a / path).read_text() and "transfuse:managed" not in effective
        assert "local" in effective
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
        assert toggle == {"enabled": False}
    finally:
        credentials.write_text(session)
    cli(a, "sync")
    snapshot = json.load(get("snapshot", full))
    assert snapshot["rev"] == initial["rev"] + 1 and snapshot["text"] == "second\n"
    assert not snapshot["conflicts"] and not json.loads(cli(a, "outbox"))
    assert snapshot["toggles"][0]["enabled"] == 0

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

    for choice in ("--ours", "--theirs"):
        base = json.load(get("snapshot", full))["rev"]
        post(doc, full, dict(text="new head", base_rev=base))
        cid = post(doc, full, dict(text="incoming" + choice, base_rev=base), 409)["conflict_id"]
        post(doc, full, dict(text="later head", base_rev=base + 1))
        cli(a, "resolve", cid, choice)
        current = json.load(get("snapshot", full))
        assert not current["conflicts"]
        assert current["text"] == ("incoming" + choice if choice == "--ours" else "later head")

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


class GitHub(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        rev = self.server.rev
        if self.path == "/repos/org/repo/commits/main":
            data = json.dumps(dict(sha=f"commit{rev}", commit=dict(tree=dict(sha="root")))).encode()
        elif self.path == "/repos/org/repo/git/trees/root?recursive=1":
            data = json.dumps(dict(tree=[
                dict(type="tree", path="skills/native", sha=f"folder{rev}"),
                dict(type="blob", path="skills/native/SKILL.md")])).encode()
        elif self.path == f"/org/repo/tar.gz/commit{rev}":
            buf = io.BytesIO()
            with tarfile.open(fileobj=buf, mode="w:gz") as archive:
                link = tarfile.TarInfo("repo/docs/readme")
                link.type = tarfile.SYMTYPE
                link.linkname = "../README"
                archive.addfile(link)
                for name in ["README", "skills/native/SKILL.md", "skills/native/sub/data"]:
                    entry = tarfile.TarInfo("repo/" + name)
                    entry.mode = 0o755 if name.endswith("/data") else 0o644
                    entry.size = 1
                    archive.addfile(entry, io.BytesIO(str(rev).encode()))
                if rev >= 3:
                    entry = tarfile.TarInfo("repo/skills/native/link" if rev == 3 else "repo/skills/native/../escape")
                    if rev == 3:
                        entry.type = tarfile.SYMTYPE
                        entry.linkname = "SKILL.md"
                    archive.addfile(entry)
            data = buf.getvalue()
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def upstream_tests(root, a, b, full):
    with ThreadingHTTPServer(("127.0.0.1", 0), GitHub) as gh:
        gh.rev = 1
        base = f"http://127.0.0.1:{gh.server_port}"
        os.environ.update(TRANSFUSE_GITHUB_API=base, TRANSFUSE_GITHUB_CODELOAD=base)
        threading.Thread(target=gh.serve_forever, daemon=True).start()
        try:
            lock = a / ".agents/.skill-lock.json"
            lock.parent.mkdir(exist_ok=True)
            lock.write_text(json.dumps({"version": 3, "skills": {"other": {"x": 1}}, "meta": 42}))
            cli(a, "add", "org/repo@main", "--skill", "native")
            skill = a / ".agents/skills/native"
            assert sorted(str(p.relative_to(skill)) for p in skill.rglob("*")) == ["SKILL.md", "sub", "sub/data"]
            assert (skill / "SKILL.md").read_text() == "1"
            assert (skill / "sub/data").stat().st_mode & 0o777 == 0o755
            entry = json.loads(lock.read_text())["skills"]["native"]
            assert entry["source"] == "org/repo" and entry["skillPath"] == "skills/native/SKILL.md"
            assert entry["skillFolderHash"] == "folder1"
            assert not json.loads(cli(a, "check", "--json"))[0]["available"]
            gh.rev = 2
            assert json.loads(cli(a, "check", "--json"))[0]["candidate"] == "commit2"
            cli(b, "sync")
            assert json.loads(cli(b, "update", "native", "--json"))[0]["status"] == "updated"
            cli(a, "sync")
            assert (skill / "SKILL.md").read_text() == "2"
            entry2 = json.loads(lock.read_text())["skills"]["native"]
            assert entry2["skillFolderHash"] == "folder2" and entry2["installedAt"] == entry["installedAt"]
            for gh.rev in [3, 4]:
                rejected(a, "update", "native")
                assert (skill / "SKILL.md").read_text() == "2"
                assert not (skill.parent / "escape").exists()
                assert json.load(get("snapshot", full))["upstream_sources"][0]["resolved_commit"] == "commit2"
            cli(a, "disable", "native")
            assert not skill.exists()
            assert json.loads(lock.read_text()) == {"version": 3, "skills": {"other": {"x": 1}}, "meta": 42}
        finally:
            gh.shutdown()

    repo = root / "repo"
    (repo / "skills/sparse").mkdir(parents=True)
    (repo / "skills/sparse/SKILL.md").write_text("git")
    (repo / "skills/not valid").mkdir()
    (repo / "skills/not valid/SKILL.md").write_text("invalid")
    def git(*args):
        return subprocess.check_output(["git", "-C", repo, *args], text=True).strip()
    git("init", "-q")
    git("add", ".")
    git("-c", "user.name=Test", "-c", "user.email=t@example.org", "commit", "-qm", "test")
    bare = root / "bare.git"
    git("clone", "-q", "--bare", ".", str(bare))
    cli(a, "add", bare.as_uri(), "--skill", "sparse")
    assert (a / ".agents/skills/sparse/SKILL.md").read_text() == "git"
    assert json.loads(lock.read_text())["skills"]["sparse"]["skillFolderHash"] == git("rev-parse", "HEAD:skills/sparse")
    cli(a, "disable", "sparse")

    delegate = root / "npx"
    delegate.write_text("""#!/bin/sh
set -eu
[ "$2" = skills ] && [ "$3" = add ] && [ "$6" = delegated ]
mkdir -p "$HOME/.agents/skills/delegated"
echo staged > "$HOME/.agents/skills/delegated/SKILL.md"
echo '{"skills":{"delegated":{"sourceUrl":"org/project","skillPath":"other/delegated/SKILL.md","skillFolderHash":"tree","commit":"id"}}}' > "$HOME/.agents/.skill-lock.json"
""")
    delegate.chmod(0o700)
    os.environ["TRANSFUSE_NPX"] = str(delegate)
    cli(a, "add", "org/project", "--skill", "delegated", "--npx")
    assert (a / ".agents/skills/delegated/SKILL.md").read_text() == "staged\n"
    assert not json.loads(cli(a, "check", "delegated", "--npx", "--json"))[0]["available"]
    cli(a, "disable", "delegated")
    assert json.loads(lock.read_text())["skills"] == {"other": {"x": 1}}

    mock = root / "claude"
    mock.write_text("""#!/usr/bin/env python3
import sys, json, os
from pathlib import Path
assert sys.argv[1] == "plugin"
if sys.argv[2] == "disable" and sys.argv[-1] == "--json":
    sys.exit("unknown option '--json'")
assert sys.argv[2] == "disable" or sys.argv[-1] == "--json"
p = Path(os.environ["HOME"]) / "plugins.json"
action = sys.argv[2]
with (p.parent / "actions").open("a") as out:
    print(action, file=out)
items = json.loads(p.read_text()) if p.exists() else []
if action == "install":
    items.append(dict(id=sys.argv[3], enabled=False, version="1", latestVersion="2"))
if action in ("enable", "disable", "update"):
    item = next(i for i in items if i["id"] == sys.argv[3])
    if action == "update":
        item["version"] = "2"
    else:
        item["enabled"] = action == "enable"
if action != "list":
    p.write_text(json.dumps(items))
print(json.dumps(items))
""")
    mock.chmod(0o700)
    os.environ["TRANSFUSE_CLAUDE"] = str(mock)
    cli(a, "add", "rain@local", "--kind", "claude-plugin", "--marketplace-source", "org/market")
    assert json.loads(cli(a, "check", "rain", "--json"))[0]["available"]
    cli(a, "update", "rain")
    cli(a, "disable", "rain")
    cli(a, "enable", "rain")
    assert {"list", "install", "enable", "disable", "update"} <= set((a / "actions").read_text().split())
    assert not (a / ".agents/skills/rain").exists()
    assert json.loads((a / "plugins.json").read_text())[0]["version"] == "2"
    external = a / ".agents/skills/from-npx"
    external.mkdir()
    (external / "SKILL.md").write_text("external")
    link = a / ".claude/skills/from-npx"
    link.symlink_to(os.path.relpath(external, link.parent))
    data = json.loads(lock.read_text())
    data["skills"]["from-npx"] = dict(source="org/repo", sourceType="github",
        sourceUrl="https://github.com/org/repo", ref="main", commit="external-commit",
        skillPath="skills/from-npx/SKILL.md", skillFolderHash="external-tree",
        installedAt="2026-01-01T00:00:00Z")
    lock.write_text(json.dumps(data))
    d, = json.loads(cli(a, "discover"))
    assert d["source_kind"] == "vercel-skills"
    cli(a, "adopt", d["id"])
    assert link.is_symlink() and (link / "SKILL.md").read_text() == "external"
    cli(a, "disable", "from-npx")
    assert not link.is_symlink() and not external.exists()
    assert "from-npx" not in json.loads(lock.read_text())["skills"]

    path = a / ".agents/skills/unmanaged"
    path.mkdir()
    (path / "SKILL.md").write_text("original")
    d, = json.loads(cli(a, "discover"))
    (path / "SKILL.md").write_text("changed")
    rejected(a, "adopt", d["id"], "--fingerprint", d["fingerprint"])
    d, = json.loads(cli(a, "discover"))
    cli(a, "adopt", d["id"])
    assert not json.loads(cli(a, "discover"))
    cli(a, "disable", "unmanaged")
    assert not path.exists()
    path.mkdir()
    (path / "SKILL.md").write_text("changed")
    matching, = json.loads(cli(a, "discover"))
    cli(a, "adopt", matching["id"])
    assert not json.loads(cli(a, "discover"))
    assert next(x for x in json.loads(cli(a, "list", "--json")) if x["name"] == "unmanaged")["rev"] == 1
    cli(a, "disable", "unmanaged")
    assert not path.exists()


class Rpc:
    def __init__(self, path):
        self.sock = socket.socket(socket.AF_UNIX)
        self.sock.settimeout(8)
        self.sock.connect(str(path))
        self.stream = self.sock.makefile("rb")
        self.seq = 0
        self.notices = []

    def read(self):
        size = int.from_bytes(self.stream.read(4), "big")
        assert 0 < size <= 16777216, size
        return json.loads(self.stream.read(size))

    def call(self, method, expect=None, **params):
        self.seq += 1
        body = json.dumps(dict(jsonrpc="2.0", method=method, id=self.seq, params=params)).encode()
        self.sock.sendall(len(body).to_bytes(4, "big") + body)
        while True:
            msg = self.read()
            if "method" in msg:
                self.notices.append(msg)
                continue
            assert msg["id"] == self.seq, msg
            if expect:
                assert msg["error"]["code"] == expect, msg
                return msg["error"]
            assert "result" in msg, msg
            return msg["result"]

    def wait(self, predicate):
        end = time.monotonic() + 8
        while time.monotonic() < end:
            msg = self.notices.pop(0) if self.notices else self.read()
            if msg["method"] == "view.changed" and predicate(msg["params"]["replace"]):
                return msg["params"]
        raise AssertionError("Missing view change")

    def close(self):
        self.stream.close()
        self.sock.close()


def terminal_session(root, home, approver=None):
    import fcntl
    import pty
    import select
    import re
    import struct
    import termios

    assert cli(home).startswith("transfuse serve")
    editor = root / "tui-editor"
    editor.write_text('#!/bin/sh\ntest -t 0 || exit 2\nstty -a | grep -q -- "-icanon" && exit 3\nprintf "local from terminal" > "$1"\n')
    editor.chmod(0o700)
    master, slave = pty.openpty()
    fcntl.ioctl(slave, termios.TIOCSWINSZ, struct.pack("HHHH", 24, 80, 0, 0))
    env = dict(environment(home), TERM="xterm-256color", EDITOR=str(editor))
    app = subprocess.Popen([exe], env=env, stdin=slave, stdout=slave, stderr=slave)
    try:
        def wait_for(needle):
            output = b""
            deadline = time.monotonic() + 8
            while time.monotonic() < deadline:
                if select.select([master], [], [], .1)[0]:
                    output += os.read(master, 65536)
                    if needle in output:
                        return output
                assert app.poll() is None, output[-1500:]
            raise AssertionError((needle, output[-1500:]))

        if approver:
            wait_for(b"Hub URL")
            os.write(master, b"\r")
            wait_for(b"Pair this machine")
            os.write(master, url.encode() + b"\r")
            screen = wait_for(b"machines approve ")
            code = re.search(rb"machines approve ([A-Z0-9]{4}-[A-Z0-9]{4})", screen)
            assert code, screen
            cli(approver, "machines", "approve", code[1].decode())
        wait_for(b"Skills")
        os.write(master, b"2")
        preview = wait_for(b"merged")
        assert b"transfuse:managed" not in preview
        os.write(master, b"e")
        wait_for(b"Saved.")
        os.write(master, b"q")
        assert app.wait(timeout=5) == 0
        assert termios.tcgetattr(slave)[3] & termios.ICANON
        assert (home / ".config/transfuse/AGENTS.local.md").read_text() == "local from terminal"
    finally:
        if app.poll() is None:
            app.kill()
            app.wait()
        os.close(slave)
        os.close(master)


def daemon_tests(root, a, b, full):
    sock = a / ".config/transfuse/daemon.sock"
    daemon = subprocess.Popen([exe, "daemon", "run"], env=environment(a))
    try:
        for _ in range(100):
            if sock.exists():
                break
            assert daemon.poll() is None
            time.sleep(.05)
        assert sock.stat().st_mode & 0o777 == 0o600
        daemon_status = json.loads(cli(a, "daemon", "status", "--json"))
        assert daemon_status["running"] is True and daemon_status["pid"] == daemon.pid
        assert daemon_status["version"] == APP_VERSION and daemon_status["protocol_version"] == 1
        assert "already running" in rejected(a, "daemon", "run")
        rpc = Rpc(sock)
        view = rpc.call("view.subscribe", version=1)
        assert view["version"] == 1 and view["session"]["state"] == "ready"
        assert "role" not in view["session"]
        assert full not in json.dumps(view) and "poll_secret" not in json.dumps(view)
        assert not next(x for x in view["skills"] if x["id"] == "claude_plugin")["applied"]
        assert next(x for x in view["skills"] if x["id"] == "rain")["applied"]
        rpc.call("skills.setEnabled", id="rain", enabled=False, op_id="disable-rain")
        disabled = rpc.call("view.subscribe", version=1)
        rain = next(x for x in disabled["skills"] if x["id"] == "rain")
        assert not rain["enabled"] and rain["applied"]
        assert "role" not in json.loads(cli(a, "status", "--json"))
        doc = rpc.call("agents.read")
        preview = rpc.call("agents.preview", target="codex", base=doc["base"], local="private", generation=3)
        assert preview["generation"] == 3 and preview["bytes"] == len(preview["text"].encode())
        assert preview["segments"] == dict(header_lines=0, base_lines=doc["base"].count("\n")+1, local_lines=1)
        assert "transfuse:managed" not in preview["text"]
        cursor_preview = rpc.call("agents.preview", target="cursor", base=doc["base"], local="private", generation=4)
        assert cursor_preview["segments"]["header_lines"] == 3
        assert cursor_preview["text"].startswith("---\nalwaysApply: true\n---\n")
        save = dict(local_hash=doc["local_hash"], text="private", op_id="private-1")
        result = rpc.call("agents.saveLocal", **save)
        assert result["status"] == "applied" and rpc.call("agents.saveLocal", **save) == result
        assert (a / ".codex/AGENTS.md").read_text() == preview["text"]
        rpc.call("agents.saveLocal", expect=-32004, local_hash=doc["local_hash"], text="stale", op_id="private-2")
        assert "private" not in json.load(get("snapshot", full))["text"]
        compiled = a / ".codex/AGENTS.md"
        compiled.write_text(preview["text"] + "\ndrift")
        rpc.wait(lambda v: any(t["id"] == "codex" and t["drift"] for t in v["targets"]))
        rpc.call("sync.run", op_id="rescan")
        state = rpc.call("view.subscribe", version=1)
        codex = next(x for x in state["targets"] if x["id"] == "codex")
        assert codex["bytes"] == len(preview["text"].encode())
        assert any(n["method"] == "view.changed" and n["params"]["replace"]["sync"]["running"] for n in rpc.notices)
        assert not state["sync"]["running"]
        assert codex["drift"] and codex["backup"]
        diff = rpc.call("agents.diff", target="codex", disk_hash=codex["disk_hash"])
        assert "drift" in diff["additions"] and diff["hunks"]
        rpc.call("agents.recover", target="codex", disk_hash=codex["disk_hash"],
                 local_hash=rpc.call("agents.read")["local_hash"], choice="regenerate", op_id="recover")
        assert compiled.read_text() == preview["text"]
        inspect = rpc.call("skills.inspect", source=(root / "bare.git").as_uri())
        assert inspect["commit"] and inspect["candidates"] == [dict(slug="sparse", subpath="skills/sparse")]
        rpc.call("skills.add", source=(root / "bare.git").as_uri(), slug="sparse", commit="stale",
                 op_id="add-stale", expect=-32004)
        b_id = next(m["id"] for m in view["machines"] if m["name"] == "b")
        rpc.call("skills.setEnabled", id="sparse", machine_id=b_id, enabled=True, op_id="remote-on")
        remote_view = rpc.call("view.subscribe", version=1)
        assert any(t["machine_id"] == b_id and t["skill_id"] == "sparse" and t["enabled"] for t in remote_view["machine_toggles"])
        rpc.call("skills.setEnabled", id="sparse", machine_id=b_id, enabled=False, op_id="remote-off")
        rpc.call("skills.setEnabled", id="sparse", enabled=True, op_id="toggle")
        assert (a / ".agents/skills/sparse/SKILL.md").exists()
        repo = root / "repo"
        (repo / "skills/sparse/SKILL.md").write_text("new git")
        subprocess.check_call(["git", "-C", repo, "-c", "user.name=Test", "-c", "user.email=t@example.org",
                               "commit", "-qam", "second"])
        subprocess.check_call(["git", "-C", repo, "push", "-q", str(root / "bare.git"), "HEAD"])
        cli(b, "sync")
        report, = json.loads(cli(b, "update", "sparse", "--json"))
        assert report["status"] == "updated"
        updated = rpc.wait(lambda v: any(x["id"] == "sparse" and x["rev"] == 2 for x in v["skills"]))["replace"]
        assert updated["sync"]["error"] is None
        assert (a / ".agents/skills/sparse/SKILL.md").read_text() == "new git"
        cli(a, "disable", "sparse")
        assert not (a / ".agents/skills/sparse").exists()
        pending = post("pair/start", "", {"name": "daemon-pair"})
        event = rpc.wait(lambda v: any(x["code"] == pending["code"] for x in v["approvals"]))
        assert event["cursor"] > view["cursor"]
        pair = next(x for x in event["replace"]["approvals"] if x["code"] == pending["code"])
        rpc.call("machines.decide", id=pair["id"], decision="approve", op_id="decide")
        paired = post("pair/poll", "", pending)
        assert paired["machine_id"] and paired["token"] and "role" not in paired
        base_rev = doc["base_rev"]
        post("docs/agents-base/revs", full, dict(base_rev=base_rev, text="theirs"))
        cid = post("docs/agents-base/revs", full, dict(base_rev=base_rev, text="mine"), 409)["conflict_id"]
        rpc.wait(lambda v: any(x["id"] == cid for x in v["conflicts"]))
        details = rpc.call("conflicts.get", id=cid)
        assert any(p["ours"] == "mine" and p["resolved"] is None for p in details["parts"])
        assert details["ours"] == "mine" and details["theirs"] == "theirs" and details["hunks"]
        rpc.call("conflicts.resolve", id=cid, choice="theirs", head_rev=base_rev, op_id="stale", expect=-32004)
        rpc.call("conflicts.resolve", id=cid, choice="ours", head_rev=base_rev + 1, op_id="resolve")
        doc_path = "docs/agents-base/revs"
        current = rpc.call("agents.read")["base_rev"]
        post(doc_path, full, dict(base_rev=current, text="a\nsame\nb"))
        post(doc_path, full, dict(base_rev=current + 1, text="hub\nsame\nb"))
        rpc.call("sync.run", op_id="refresh-before-save")
        rpc.call("agents.saveBase", base_rev=current + 1, text="a\nsame\nlocal", op_id="merge")
        assert json.load(get("snapshot", full))["text"] == "hub\nsame\nlocal"
        rpc.call("agents.saveBase", base_rev=current + 1, text="overlap\nsame\nb", op_id="overlap", expect=-32006)
        conflict, = json.load(get("snapshot", full))["conflicts"]
        editor = root / "resolve-local"
        editor.write_text('#!/bin/sh\nset -e\n"$CLIENT" daemon status > "$HOME/editor-status"\nprintf merged > "$1"\n')
        editor.chmod(0o700)
        subprocess.run([exe, "resolve", conflict["conflict_id"], "--edit"], timeout=8, check=True,
                       env=dict(environment(a), EDITOR=str(editor), CLIENT=exe))
        assert json.loads((a / "editor-status").read_text())["pid"] == daemon.pid
        assert json.load(get("snapshot", full))["text"] == "merged"

        editor.write_text('#!/bin/sh\nprintf recovered > "$1"\nprintf external > "$HOME/.config/transfuse/AGENTS.local.md"\n')
        error = rejected(a, "edit-local", editor=str(editor))
        assert "recovered" in error
        assert rpc.call("agents.read")["local"] == "external"
        assert not list((a / ".config/transfuse").glob("edit-*.md"))
        staged = root / "temp-skill"
        staged.mkdir()
        (staged / "SKILL.md").write_text("watch")
        staged.rename(a / ".agents/skills/watched")
        change = rpc.wait(lambda v: any(x["slug"] == "watched" for x in v["discoveries"]))
        d, = change["replace"]["discoveries"]
        rpc.call("skills.dismiss", id=d["id"], fingerprint=d["fingerprint"], op_id="dismiss")
        assert json.loads(cli(a, "discover")) == []
        (a / ".agents/skills/watched/SKILL.md").write_text("second")
        change = rpc.wait(lambda v: any(x["slug"] == "watched" for x in v["discoveries"]))
        d, = change["replace"]["discoveries"]
        rpc.call("skills.adopt", id=d["id"], fingerprint=d["fingerprint"], op_id="adopt")
        detail = rpc.call("skills.get", id="watched")
        assert detail["placements"]
        assert len(detail["machines"]) >= 2
        assert any(m["enabled"] and m["machine_id"] == view["session"]["machine_id"] for m in detail["machines"])
        catalog = rpc.call("view.subscribe", version=1)["skills"]
        assert next(x for x in catalog if x["slug"] == "watched")["description"] == "second"
        plug = a / "plugins.json"
        plug.write_text(json.dumps(json.loads(plug.read_text()) + [dict(id="discovered@market", enabled=True, version="1")]))
        (a / ".claude/plugins/installed_plugins.json").write_text("external")
        change = rpc.wait(lambda v: any(x["plugin_id"] == "discovered@market" for x in v["discoveries"]))
        d, = change["replace"]["discoveries"]
        actions = (a / "actions").read_text()
        staged.mkdir()
        (staged / "SKILL.md").write_text("unrelated")
        unrelated = a / ".agents/skills/unrelated"
        staged.rename(unrelated)
        change = rpc.wait(lambda v: any(x["slug"] == "unrelated" for x in v["discoveries"]))
        assert d in change["replace"]["discoveries"]
        assert (a / "actions").read_text() == actions
        unrelated.rename(staged)
        rpc.call("skills.adopt", id=d["id"], fingerprint=d["fingerprint"], op_id="plugin-adoption")
        assert rpc.call("skills.get", id="discovered")["plugin_id"] == "discovered@market"
        assert not (a / ".agents/skills/discovered").exists()
        folder = root / "rpc-skill"
        folder.mkdir()
        (folder / "SKILL.md").write_text("first")
        rpc.call("skills.publish", path=str(folder), slug="rpc-skill", base_rev=0, op_id="publish")
        snapshot = json.load(get("snapshot", full))
        manifest = next(x["manifest"] for x in snapshot["skills"] if x["slug"] == "rpc-skill")
        (folder / "SKILL.md").write_text("second")
        rpc.call("skills.publish", path=str(folder), slug="rpc-skill", base_rev=1, op_id="publish2")
        other = next(x["manifest"] for x in snapshot["skills"] if x["slug"] == "sparse")
        assert other != manifest
        conflict = post("skills/rpc-skill/revs", full, dict(base_rev=1, manifest=json.loads(other)), 409)
        cid = conflict["conflict_id"]
        index = rpc.call("conflicts.get", id=cid)
        assert index["paths"] == ["SKILL.md"]
        content = rpc.call("conflicts.file", id=cid, path="SKILL.md")
        assert content["parts"] == [dict(base="first", ours="new git", theirs="second", resolved=None)]
        assert (content["base"], content["ours"], content["theirs"]) == ("first", "new git", "second")
        rpc.call("conflicts.abandon", id=cid, op_id="abandon")
        cid = post("skills/rpc-skill/revs", full, dict(base_rev=1, manifest=json.loads(other)), 409)["conflict_id"]
        edited = "Résolu ✓\n"
        resolution = dict(id=cid, choice="edit", head_rev=2, op_id="resolve-bundle")
        original = json.loads(manifest)[0]["hash"]
        rpc.call("conflicts.resolve", expect=-32602, content=[dict(path="SKILL.md", text=edited, hash=original)], **resolution)
        rpc.call("conflicts.resolve", expect=-32602, content=[dict(path="SKILL.md", text="a\0b")], **resolution)
        files = [dict(path="SKILL.md", text=edited), dict(path="old.txt", hash=original)]
        rpc.call("conflicts.resolve", content=files, **resolution)
        snapshot = json.load(get("snapshot", full))
        skill = next(x for x in snapshot["skills"] if x["slug"] == "rpc-skill")
        digest = hashlib.sha256(edited.encode()).hexdigest()
        assert skill["rev"] == 3 and not snapshot["conflicts"]
        assert json.loads(skill["manifest"]) == [dict(path="SKILL.md", hash=digest), files[1]]
        assert get("blobs/" + digest, full).read() == edited.encode()
        terminal_session(root, a)
        rpc.close()
    finally:
        daemon.terminate()
        daemon.wait(timeout=5)
    assert not json.loads(cli(a, "daemon", "status", "--json"))["running"]
    assert not sock.exists()



class SlowPairing(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        if self.path == "/api/v1/pair/start":
            body = b'{"code":"WAIT","poll_secret":"secret"}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path == "/api/v1/pair/cancel":
            self.send_error(503)
        else:
            assert self.path == "/api/v1/pair/poll"
            self.server.polling.set()
            self.server.release.wait(5)


def login_daemon(root, a, full):
    home = root / "rpc"
    sock = home / ".config/transfuse/daemon.sock"
    daemon = subprocess.Popen([exe, "daemon", "run"], env=environment(home))
    try:
        for _ in range(100):
            if sock.exists():
                break
            assert daemon.poll() is None
            time.sleep(.05)
        rpc = Rpc(sock)
        signed_out = rpc.call("view.subscribe", version=1)
        assert signed_out["session"]["state"] == "signed_out"
        assert signed_out["sync"]["transport"] == "connecting"
        with ThreadingHTTPServer(("127.0.0.1", 0), SlowPairing) as slow:
            slow.polling = threading.Event()
            slow.release = threading.Event()
            threading.Thread(target=slow.serve_forever, daemon=True).start()
            peer = Rpc(sock)
            try:
                attempt = rpc.call("login.start", hub=f"http://127.0.0.1:{slow.server_port}", name="slow")
                assert slow.polling.wait(3)
                peer.sock.settimeout(1)
                assert peer.call("daemon.status")["pid"] == daemon.pid
                rpc.call("login.cancel", attempt_id=attempt["attempt_id"])
            finally:
                slow.release.set()
                peer.close()
                slow.shutdown()
        init = rpc.call("login.start", hub=url, name="cancelled", op_id="first")
        rpc.call("login.cancel", attempt_id="stale", expect=-32004)
        pending, = json.load(get("snapshot", full))["pending_pairs"]
        assert pending["code"] == init["code"]
        rpc.call("login.cancel", attempt_id=init["attempt_id"], op_id="second")
        assert json.load(get("snapshot", full))["pending_pairs"] == []
        assert "No pending request" in rejected(a, "machines", "deny", init["code"])
        with subprocess.Popen([exe, "login", url, "--name", "denied"], env=environment(home),
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) as login:
            try:
                code = login.stdout.readline().strip().split()[-1]
                cli(a, "machines", "deny", code)
                assert login.wait(timeout=8) == 1
                assert "Pairing denied" in login.stderr.read()
            finally:
                if login.poll() is None:
                    login.terminate()
        start = rpc.call("login.start", hub=url, name="paired", op_id="third")
        assert "poll_secret" not in start
        cli(a, "machines", "approve", start["code"])
        msg = rpc.read()
        assert msg["method"] == "login.progress" and msg["params"]["state"] == "ready", msg
        assert rpc.read()["method"] == "view.reset"
        peer_view = rpc.call("view.subscribe", version=1)
        assert peer_view["session"]["state"] == "ready" and "role" not in peer_view["session"]
        issued = rpc.call("machines.invite", ttl_seconds=300, op_id="peer-invite")
        assert issued["code"].startswith("INV-")
        rpc.call("machines.revoke", expect=-32602, id=peer_view["session"]["machine_id"], op_id="self-revoke")
        other = post("pair/start", "", {"name": "other"})
        rpc.call("login.start", hub=url, name="switch")
        invite = post("invites", full, dict(ttl=60))
        rpc.call("login.redeem", hub=url, name="switch", code=invite["code"])
        pending, = json.load(get("snapshot", full))["pending_pairs"]
        assert pending["code"] == other["code"]
        post("pair/cancel", "", other)
        rpc.close()
        invite = post("invites", full, dict(ttl=60))
        cli(home, "login", url, "--name", "redeemed", "--code", invite["code"])
        assert "role" not in json.loads(cli(home, "status", "--json"))
    finally:
        daemon.terminate()
        daemon.wait(timeout=5)

    def definition(platform):
        return cli(home, "daemon", "install", "--print", "--platform", platform)
    unit = definition("linux")
    assert 'ExecStart="' + exe + '" daemon run' in unit
    for key in ("CLAUDE_CONFIG_DIR", "CODEX_HOME", "TRANSFUSE_CREDENTIAL_STORE"):
        assert f'Environment="{key}={environment(home)[key]}"' in unit
    assert f'Environment="PATH={home}/.local/bin:' in unit and os.environ["PATH"] in unit
    assert plistlib.loads(definition("macos").encode())["ProgramArguments"] == [exe, "daemon", "run"]
    xml = ET.fromstring(definition("windows"))
    assert xml.findtext(".//{*}Command") == exe and xml.findtext(".//{*}Arguments") == "daemon run"
    for field in ("DisallowStartIfOnBatteries", "StopIfGoingOnBatteries"):
        assert xml.findtext(".//{*}" + field) == "false"
    assert xml.findtext(".//{*}RestartOnFailure/{*}Interval") == "PT1M"
    assert xml.findtext(".//{*}RestartOnFailure/{*}Count") == "3"



def exercise(root, code):
    a, b = root / "a", root / "b"
    abandoned = post("pair/start", "", {"name": "a"})
    cli(a, "login", url, "--name", "a", "--code", code)
    first = json.loads((a / ".config/transfuse/credentials").read_text())
    full = first["auth"]["token"]
    assert json.load(get("snapshot", full))["pending_pairs"] == []
    post("pair/poll", "", abandoned, status=403)
    for ttl in ("30s", "10m", "1h", "60"):
        invite = json.loads(cli(a, "machines", "invite", "--ttl", ttl))["code"]
    assert "TTL" in rejected(a, "machines", "invite", "--ttl", "25h")
    cli(b, "login", url, "--name", "b", "--code", invite)
    assert "Cannot revoke this machine" in rejected(a, "machines", "revoke", "a")
    cli(a, "sync")
    cursor = json.loads(cli(a, "status", "--json"))["last_seq"]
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
            assert json.load(get("snapshot", token))["pending_pairs"][0]["code"] == pair_code
            cli(b, "machines", "approve", pair_code)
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
    upstream_tests(root, a, b, full)
    daemon_tests(root, a, b, full)
    login_daemon(root, a, full)
    newcomer = root / "terminal"
    daemon = subprocess.Popen([exe, "daemon", "run"], env=environment(newcomer))
    try:
        terminal_session(root, newcomer, a)
        assert "role" not in json.loads(cli(newcomer, "status", "--json"))
    finally:
        daemon.terminate()
        daemon.wait(timeout=5)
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
        # Finding 3: conflicting publish exits non-zero and prints the conflict ID.
        (src / "SKILL.md").write_text("from-a")
        cli(a, "publish", str(src))
        b_src = root / "demo-b"
        b_src.mkdir()
        (b_src / "SKILL.md").write_text("from-b")
        assert "Conflict " in rejected(b, "publish", str(b_src), "--name", "demo")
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


def app_updates(root):
    import shutil
    repo_root = Path(__file__).resolve().parent.parent
    release_script = repo_root / "scripts" / "release.py"

    home = root / "uh"
    home.mkdir()
    ver_info = json.loads(cli(home, "version", "--json"))
    assert ver_info["name"] == "transfuse" and ver_info["version"] == APP_VERSION
    assert ver_info["protocol_version"] == 1
    target = ver_info["target"]
    assert APP_VERSION in cli(home, "--version")

    # Generate an Ed25519 release signing keypair with strict 0600 permissions.
    key_path = root / "release.key"
    keygen_out = subprocess.check_output(
        [sys.executable, str(release_script), "keygen", "--out", str(key_path)],
        text=True, timeout=15
    )
    assert key_path.stat().st_mode & 0o777 == 0o600
    pubkey = keygen_out.split('UPDATE_PUBKEY_HEX = "')[1].split('"')[0]
    assert len(pubkey) == 64

    # Prepare v9.9.9 CLI + sibling GUI mock binaries that pass preflight version checks.
    # For the daemon rollback test, the CLI mock reports version 9.9.9 on `version --json`,
    # but delegates `daemon run` to the real 0.1.0 binary so the new daemon actually starts
    # with the wrong version (reproducing Opus Finding #1).
    feed_dir = root / "feed"
    new_cli = root / "new-transfuse"
    new_cli.write_text(
        "#!/bin/sh\n"
        f'if [ "$1" = "version" ]; then echo \'{{"name":"transfuse","version":"9.9.9","protocol_version":1,"target":"{target}"}}\'; exit 0; fi\n'
        f'if [ "$1" = "daemon" ] && [ "$2" = "run" ]; then exec "{exe}" daemon run; fi\n'
        "echo upgraded-cli-9.9.9\n"
    )
    new_cli.chmod(0o755)
    new_gui = root / "new-transfuse-gui"
    new_gui.write_text(
        "#!/bin/sh\n"
        f'if [ "$1" = "--version" ]; then echo \'{{"name":"transfuse-gui","version":"9.9.9","protocol_version":1,"target":"{target}"}}\'; exit 0; fi\n'
        "echo upgraded-gui-9.9.9\n"
    )
    new_gui.chmod(0o755)
    subprocess.check_call([
        sys.executable, str(release_script), "package",
        "--version", "9.9.9",
        "--key", str(key_path),
        "--out", str(feed_dir),
        "--target", target,
        "--cli", str(new_cli),
        "--gui", str(new_gui),
        "--verify-binary",
    ], timeout=15)
    assert not (feed_dir / "stable.json").exists()
    subprocess.check_call([
        sys.executable, str(release_script), "promote",
        "--version", "9.9.9",
        "--key", str(key_path),
        "--out", str(feed_dir),
    ], timeout=15)
    assert (feed_dir / "stable.json").is_file()

    # Also package a CLI-only v9.9.8 release to verify matched-pair refusal when sibling GUI exists.
    subprocess.check_call([
        sys.executable, str(release_script), "package",
        "--version", "9.9.8",
        "--key", str(key_path),
        "--out", str(feed_dir),
        "--target", target,
        "--cli", str(new_cli),
    ], timeout=15)

    # Serve the static feed over loopback HTTP with ETag / 304 support.
    requests_seen = []
    tamper = {"enabled": False}

    class FeedHandler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_GET(self):
            rel = self.path.lstrip("/")
            requests_seen.append((rel, self.headers.get("If-None-Match", "")))
            path = feed_dir / rel
            if not path.is_file():
                self.send_response(404)
                self.end_headers()
                return
            data = path.read_bytes()
            if tamper["enabled"] and rel == "stable.json":
                data = data.replace(b"9.9.9", b"9.9.7")
            etag = '"' + hashlib.sha256(data).hexdigest()[:16] + '"'
            if self.headers.get("If-None-Match") == etag and not tamper["enabled"]:
                self.send_response(304)
                self.send_header("ETag", etag)
                self.end_headers()
                return
            self.send_response(200)
            self.send_header("ETag", etag)
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = ThreadingHTTPServer(("127.0.0.1", 0), FeedHandler)
    feed_url = f"http://127.0.0.1:{server.server_address[1]}"
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        # Install isolated copies of transfuse + transfuse-gui to test full self-upgrade.
        install_dir = root / "install-bin"
        install_dir.mkdir()
        inst_cli = install_dir / "transfuse"
        inst_gui = install_dir / "transfuse-gui"
        shutil.copy2(exe, inst_cli)
        inst_cli.chmod(0o755)
        inst_gui.write_text("#!/bin/sh\necho old-gui\n")
        inst_gui.chmod(0o755)
        orig_cli_sha = hashlib.sha256(inst_cli.read_bytes()).hexdigest()

        env = dict(environment(home), TRANSFUSE_UPDATE_URL=feed_url, TRANSFUSE_UPDATE_PUBKEY=pubkey)

        # CLI flag parsing: --help prints usage without upgrading, unknown flag fails cleanly.
        help_out = subprocess.check_output([str(inst_cli), "upgrade", "--help"], env=env, text=True, timeout=10)
        assert "Usage: transfuse upgrade" in help_out
        bad_flag = subprocess.run([str(inst_cli), "upgrade", "--chek"], env=env, text=True, capture_output=True, timeout=10)
        assert bad_flag.returncode == 1 and "unknown option" in bad_flag.stderr.lower(), bad_flag.stderr
        assert hashlib.sha256(inst_cli.read_bytes()).hexdigest() == orig_cli_sha

        # Matched-pair rule: upgrading to CLI-only v9.9.8 when sibling GUI exists must fail.
        partial_res = subprocess.run([str(inst_cli), "upgrade", "9.9.8"], env=env, text=True, capture_output=True, timeout=15)
        assert partial_res.returncode == 1 and "transfuse-gui" in partial_res.stderr.lower(), partial_res.stderr

        # First check fetches 200; second check sends If-None-Match and uses 304 cached verified manifest.
        check1 = json.loads(subprocess.check_output([str(inst_cli), "upgrade", "--check", "--json"], env=env, text=True, timeout=15))
        assert check1["update_available"] is True and check1["latest_version"] == "9.9.9"
        assert check1["install_method"] == "self" and check1["writable"] is True
        check2 = json.loads(subprocess.check_output([str(inst_cli), "upgrade", "--check", "--json"], env=env, text=True, timeout=15))
        assert check2["latest_version"] == "9.9.9"
        assert any(rel == "stable.json" and etag != "" for rel, etag in requests_seen), requests_seen

        # Tampered manifest must be rejected by Ed25519 signature verification.
        tamper["enabled"] = True
        tamper_res = subprocess.run([str(inst_cli), "upgrade", "--check"], env=env, text=True, capture_output=True, timeout=15)
        assert tamper_res.returncode == 1 and "signature" in tamper_res.stderr.lower(), tamper_res.stderr
        tamper["enabled"] = False

        # Running-daemon rollback check with a real daemon that starts with wrong version (0.1.0 instead of 9.9.9).
        # Verifies: new daemon does NOT delete .prev, health check detects wrong version, rollback restores BOTH
        # original 0.1.0 CLI binary and old GUI, deletes bad staged dir, records failed version, and brings original daemon back up.
        rb_home = root / "rb"
        rb_home.mkdir()
        rb_env = dict(environment(rb_home), TRANSFUSE_UPDATE_URL=feed_url, TRANSFUSE_UPDATE_PUBKEY=pubkey, TRANSFUSE_DISABLE_AUTOUPDATE="1")
        daemon_proc = subprocess.Popen([str(inst_cli), "daemon", "run"], env=rb_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            for _ in range(50):
                st = json.loads(subprocess.check_output([str(inst_cli), "daemon", "status"], env=rb_env, text=True, timeout=10))
                if st.get("running"):
                    assert st["version"] == APP_VERSION
                    break
                time.sleep(0.1)
            else:
                raise AssertionError("Daemon did not start for rollback test")
            rb_res = subprocess.run([str(inst_cli), "upgrade"], env=rb_env, text=True, capture_output=True, timeout=25)
            assert rb_res.returncode == 1 and "rolled back" in rb_res.stderr.lower(), rb_res.stderr
            assert hashlib.sha256(inst_cli.read_bytes()).hexdigest() == orig_cli_sha
            assert "old-gui" in inst_gui.read_text()
            assert not (rb_home / ".config/transfuse/updates/v9.9.9").exists()
            assert (rb_home / ".config/transfuse/update-failed-version").read_text().strip() == "9.9.9"
            for _ in range(50):
                st_after = json.loads(subprocess.check_output([str(inst_cli), "daemon", "status"], env=rb_env, text=True, timeout=10))
                if st_after.get("running") and st_after.get("version") == APP_VERSION:
                    break
                time.sleep(0.1)
            else:
                raise AssertionError(f"Rolled-back daemon did not come back up: {st_after}")
        finally:
            sock_path = rb_home / ".config/transfuse/daemon.sock"
            if sock_path.exists():
                with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                    s.connect(str(sock_path))
                    payload = b'{"jsonrpc":"2.0","id":1,"method":"daemon.stop","params":{}}'
                    s.sendall(len(payload).to_bytes(4, "big") + payload)
                    time.sleep(0.2)
            if daemon_proc.poll() is None:
                daemon_proc.terminate()
                daemon_proc.wait(timeout=5)

        # Hung-hub check (H3 + Mac Finding 1): even when a hub stalls GET /api/v1/snapshot during BOTH
        # startup sync AND an explicit sync.run RPC, daemon.status and daemon.stop must answer promptly.
        hung_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        hung_sock.bind(("127.0.0.1", 0))
        hung_sock.listen(8)
        hung_port = hung_sock.getsockname()[1]
        hung_conns = []
        hung_stop = threading.Event()
        def accept_hung():
            hung_sock.settimeout(0.2)
            while not hung_stop.is_set():
                try:
                    c, _ = hung_sock.accept()
                    hung_conns.append(c)
                except OSError:
                    pass
        hung_thread = threading.Thread(target=accept_hung, daemon=True)
        hung_thread.start()
        hh_home = root / "hh"
        (hh_home / ".config/transfuse").mkdir(parents=True)
        (hh_home / ".config/transfuse/credentials").write_text(json.dumps({
            "url": f"http://127.0.0.1:{hung_port}",
            "auth": {"machine_id": "hung-test", "token": "tok"},
        }))
        # Plugin discovery can take longer than the startup window for status requests.
        slow_plugin = hh_home / "claude"
        slow_plugin.write_text("#!/bin/sh\nsleep 0.35\necho '[]'\n")
        slow_plugin.chmod(0o700)
        hh_env = dict(environment(hh_home), TRANSFUSE_DISABLE_AUTOUPDATE="1", TRANSFUSE_CLAUDE=str(slow_plugin))
        hh_daemon = subprocess.Popen([str(inst_cli), "daemon", "run"], env=hh_env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
        try:
            answered = 0
            deadline = time.monotonic() + 5
            while time.monotonic() < deadline:
                res = subprocess.run([str(inst_cli), "daemon", "status"], env=hh_env, text=True, capture_output=True, timeout=3)
                if res.returncode == 0:
                    st = json.loads(res.stdout)
                    if st.get("running") and st.get("version") == APP_VERSION:
                        answered += 1
                        if answered >= 2:
                            break
                time.sleep(0.05)
            assert answered >= 2, "Daemon failed to answer daemon.status promptly with hung hub"
            # Trigger an explicit sync.run while the hub is stalled; daemon.status and daemon.stop must still reply immediately.
            hh_sock = hh_home / ".config/transfuse/daemon.sock"
            with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as s:
                s.connect(str(hh_sock))
                req = b'{"jsonrpc":"2.0","id":7,"method":"sync.run","params":{}}'
                s.sendall(len(req).to_bytes(4, "big") + req)
                time.sleep(0.35)
                during_sync = json.loads(subprocess.check_output([str(inst_cli), "daemon", "status"], env=hh_env, text=True, timeout=3))
                assert during_sync["running"] is True and during_sync["version"] == APP_VERSION
                stop_req = b'{"jsonrpc":"2.0","id":8,"method":"daemon.stop","params":{}}'
                s.sendall(len(stop_req).to_bytes(4, "big") + stop_req)
                assert hh_daemon.wait(timeout=3) == 0
        finally:
            if hh_daemon.poll() is None:
                hh_daemon.terminate()
            hung_stop.set()
            hung_sock.close()
            hung_thread.join()
            for c in hung_conns:
                c.close()
            if hh_daemon.poll() is None:
                hh_daemon.wait(timeout=5)

        # Full stopped-daemon self-upgrade swaps both CLI and sibling GUI atomically and supports --json.
        up_info = json.loads(subprocess.check_output([str(inst_cli), "upgrade", "--json"], env=env, text=True, timeout=20))
        assert up_info["upgraded"] is True and up_info["from"] == APP_VERSION and up_info["to"] == "9.9.9"
        assert up_info["gui_upgraded"] is True
        assert subprocess.check_output([str(inst_cli)], text=True, timeout=5).strip() == "upgraded-cli-9.9.9"
        assert subprocess.check_output([str(inst_gui)], text=True, timeout=5).strip() == "upgraded-gui-9.9.9"
        assert not (install_dir / "transfuse.prev").exists()
        assert not (install_dir / "transfuse-gui.prev").exists()
    finally:
        server.shutdown()
        server.server_close()


def tls_cert_rejection(root):
    import shutil
    import ssl
    if not shutil.which("openssl"):
        return
    tls_dir = root / "tls-test"
    tls_dir.mkdir()
    cert = tls_dir / "cert.pem"
    key = tls_dir / "key.pem"
    home = tls_dir / "home"
    home.mkdir()
    subprocess.run(
        [
            "openssl", "req", "-x509", "-newkey", "ec",
            "-pkeyopt", "ec_paramgen_curve:prime256v1",
            "-nodes", "-days", "1",
            "-subj", "/CN=127.0.0.1",
            "-addext", "subjectAltName=IP:127.0.0.1",
            "-keyout", str(key), "-out", str(cert),
        ],
        check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
    )
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.minimum_version = ssl.TLSVersion.TLSv1_3
    ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    ctx.load_cert_chain(str(cert), str(key))
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("127.0.0.1", 0))
    port = srv.getsockname()[1]
    srv.listen(1)
    srv.settimeout(10)
    observed = {}
    def serve():
        try:
            raw, _ = srv.accept()
            raw.settimeout(5)
            observed["accepted"] = True
            try:
                with ctx.wrap_socket(raw, server_side=True) as tls_sock:
                    observed["http_bytes"] = len(tls_sock.recv(4096))
            except ssl.SSLError as e:
                observed["ssl_error"] = str(e)
            finally:
                raw.close()
        finally:
            srv.close()
    t = threading.Thread(target=serve, daemon=True)
    t.start()
    res = subprocess.run(
        [exe, "login", f"https://127.0.0.1:{port}", "--code", "TEST-CODE"],
        env=environment(home), text=True, capture_output=True, timeout=15,
    )
    t.join(timeout=5)
    assert res.returncode == 1, f"Expected TLS rejection, got rc={res.returncode}: {res.stderr}"
    assert observed.get("accepted") is True, observed
    assert "http_bytes" not in observed, f"Client must not send HTTP over untrusted cert: {observed}"
    err_upper = observed.get("ssl_error", "").upper()
    assert "UNKNOWN_CA" in err_upper or "BAD_CERTIFICATE" in err_upper, f"Expected cert-validation TLS alert, got: {observed}"


def concurrent_startup(root):
    # Multiple processes initializing a fresh $HOME/.config/transfuse at once must not race with EEXIST.
    for trial in range(15):
        home = root / f"race-{trial}"
        home.mkdir()
        env = environment(home)
        procs = [
            subprocess.Popen([exe, "daemon", "status"], env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
            for _ in range(12)
        ]
        for p in procs:
            out, err = p.communicate(timeout=15)
            assert p.returncode == 0, f"trial {trial}: rc={p.returncode} stderr={err!r} stdout={out!r}"
            parsed = json.loads(out)
            assert parsed.get("running") is False, parsed
        cfg = home / ".config" / "transfuse"
        assert cfg.is_dir()
        if os.name != "nt":
            assert (cfg.stat().st_mode & 0o777) == 0o700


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
        app_updates(root)
        tls_cert_rejection(root)
        concurrent_startup(root)
        print("HTTP, SSE, CLI and App Updates test passed")
    finally:
        hub.terminate()
        hub.wait(timeout=5)
