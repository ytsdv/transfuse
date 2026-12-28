#!/usr/bin/env python3
"""End-to-end tests for scripts/install.sh and scripts/install.ps1 against a local release feed."""

import functools
import http.server
import os
from pathlib import Path
import platform
import shutil
import socketserver
import subprocess
import sys
import tempfile
import threading

ROOT = Path(__file__).resolve().parent.parent


def detect_target() -> str:
    sys_name = platform.system()
    machine = platform.machine().lower()
    if sys_name == "Darwin" and machine in ("arm64", "aarch64"):
        return "macos-arm64"
    if sys_name == "Linux" and machine in ("x86_64", "amd64"):
        return "linux-x86_64"
    if sys_name == "Windows" and machine in ("amd64", "x86_64"):
        return "windows-x86_64"
    raise SystemExit(f"Unsupported test host: {sys_name}/{machine}")


def build_fixture(work: Path, target: str) -> tuple[Path, Path]:
    key_path = work / "release.key"
    feed_dir = work / "feed"
    bins_dir = work / "bins"
    bins_dir.mkdir(parents=True, exist_ok=True)

    is_win = target.startswith("windows-")
    if is_win:
        cli = bins_dir / "transfuse.exe"
        gui = bins_dir / "transfuse-gui.exe"
        cli.write_bytes(b"MZfake-transfuse-cli-0.1.0\n")
        gui.write_bytes(b"MZfake-transfuse-gui-0.1.0\n")
    else:
        cli = bins_dir / "transfuse"
        gui = bins_dir / "transfuse-gui"
        cli.write_text("#!/bin/sh\necho transfuse-0.1.0\n", encoding="utf-8")
        gui.write_text("#!/bin/sh\necho transfuse-gui-0.1.0\n", encoding="utf-8")
        cli.chmod(0o755)
        gui.chmod(0o755)

    subprocess.run(
        [sys.executable, str(ROOT / "scripts/release.py"), "keygen", "--out", str(key_path)],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    cmd = [
        sys.executable,
        str(ROOT / "scripts/release.py"),
        "package",
        "--version",
        "0.1.0",
        "--key",
        str(key_path),
        "--out",
        str(feed_dir),
        "--target",
        target,
        "--cli",
        str(cli),
        "--gui",
        str(gui),
        "--publish-stable",
    ]
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)
    return feed_dir, key_path


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, format, *args):
        pass


def start_server(directory: Path):
    handler = functools.partial(QuietHandler, directory=str(directory))
    httpd = socketserver.TCPServer(("127.0.0.1", 0), handler)
    port = httpd.server_address[1]
    thread = threading.Thread(target=httpd.serve_forever, daemon=True)
    thread.start()
    return httpd, f"http://127.0.0.1:{port}"


def test_unix(work: Path, base_url: str, feed_dir: Path, target: str):
    install_sh = ROOT / "scripts/install.sh"

    # 1. Default install (CLI + GUI + PATH RC update + idempotent re-run)
    home1 = work / "home1"
    home1.mkdir()
    install_dir1 = home1 / ".local/bin"
    env1 = os.environ.copy()
    env1.update({"HOME": str(home1), "SHELL": "/bin/zsh", "PATH": "/usr/bin:/bin"})
    out = subprocess.check_output(
        ["sh", str(install_sh), "--base-url", base_url, "--dir", str(install_dir1)],
        env=env1,
        text=True,
    )
    assert "Installed transfuse v0.1.0" in out, out
    assert (install_dir1 / "transfuse").is_file()
    assert (install_dir1 / "transfuse-gui").is_file()
    assert subprocess.check_output([str(install_dir1 / "transfuse")], text=True).strip() == "transfuse-0.1.0"
    assert subprocess.check_output([str(install_dir1 / "transfuse-gui")], text=True).strip() == "transfuse-gui-0.1.0"
    zshrc = (home1 / ".zshrc").read_text(encoding="utf-8")
    assert str(install_dir1) in zshrc

    # Re-running should not duplicate the PATH line in ~/.zshrc
    subprocess.check_call(
        ["sh", str(install_sh), "--base-url", base_url, "--dir", str(install_dir1)],
        env=env1,
        stdout=subprocess.DEVNULL,
    )
    assert (home1 / ".zshrc").read_text(encoding="utf-8").count(str(install_dir1)) == 1

    # 2. --cli-only + --version + --no-modify-path + pure POSIX awk parser (no python3/jq on PATH)
    home2 = work / "home2"
    home2.mkdir()
    install_dir2 = home2 / "bin"
    minimal_bin = work / "minbin"
    minimal_bin.mkdir()
    for tool in ("sh", "uname", "curl", "wget", "tar", "gzip", "awk", "sed", "mktemp", "mkdir", "cp", "mv", "rm", "chmod", "basename", "dirname", "grep", "sha256sum", "shasum", "openssl", "xattr"):
        found = shutil.which(tool)
        if found:
            link = minimal_bin / tool
            if not link.exists():
                link.symlink_to(found)
    env2 = {
        "HOME": str(home2),
        "SHELL": "/bin/bash",
        "PATH": str(minimal_bin),
        "TMPDIR": str(work),
    }
    subprocess.check_call(
        [
            "sh",
            str(install_sh),
            "--base-url",
            base_url,
            "--version",
            "0.1.0",
            "--dir",
            str(install_dir2),
            "--cli-only",
            "--no-modify-path",
        ],
        env=env2,
        stdout=subprocess.DEVNULL,
    )
    assert (install_dir2 / "transfuse").is_file()
    assert not (install_dir2 / "transfuse-gui").exists()
    assert not (home2 / ".bashrc").exists()

    # 3. SHA-256 mismatch must fail without installing the tampered binary
    bad_dir = work / "home3/bin"
    archive = feed_dir / f"releases/v0.1.0/transfuse-{target}.tar.gz"
    orig = archive.read_bytes()
    try:
        archive.write_bytes(orig + b"tampered")
        res = subprocess.run(
            ["sh", str(install_sh), "--base-url", base_url, "--dir", str(bad_dir), "--no-modify-path"],
            env=env1,
            capture_output=True,
            text=True,
        )
        assert res.returncode != 0, "Expected SHA-256 mismatch failure"
        assert "SHA-256 mismatch" in res.stderr, res.stderr
        assert not (bad_dir / "transfuse").exists()
    finally:
        archive.write_bytes(orig)

    print(f"ok: install.sh passed all checks ({target})")


def test_windows(work: Path, base_url: str, feed_dir: Path, target: str):
    install_ps1 = ROOT / "scripts/install.ps1"
    shells = [s for s in (shutil.which("powershell.exe"), shutil.which("pwsh")) if s]
    if not shells:
        raise SystemExit("No PowerShell binary found on Windows runner")

    install_dir = work / "win-bin"
    for shell in shells:
        # First run installs fresh; second run verifies overwrite on existing binaries (including PS 5.1)
        for _ in range(2):
            subprocess.check_call(
                [
                    shell,
                    "-NoProfile",
                    "-ExecutionPolicy",
                    "Bypass",
                    "-File",
                    str(install_ps1),
                    "-BaseUrl",
                    base_url,
                    "-InstallDir",
                    str(install_dir),
                    "-NoModifyPath",
                    "-NoShortcut",
                ],
                stdout=subprocess.DEVNULL,
            )
        exe = install_dir / "transfuse.exe"
        gui_exe = install_dir / "transfuse-gui.exe"
        assert exe.is_file() and exe.read_bytes() == b"MZfake-transfuse-cli-0.1.0\n"
        assert gui_exe.is_file() and gui_exe.read_bytes() == b"MZfake-transfuse-gui-0.1.0\n"

    shell = shells[0]

    # -CliOnly skips transfuse-gui.exe
    cli_only_dir = work / "win-cli-only"
    subprocess.check_call(
        [
            shell,
            "-NoProfile",
            "-ExecutionPolicy",
            "Bypass",
            "-File",
            str(install_ps1),
            "-BaseUrl",
            base_url,
            "-InstallDir",
            str(cli_only_dir),
            "-CliOnly",
            "-NoModifyPath",
            "-NoShortcut",
        ],
        stdout=subprocess.DEVNULL,
    )
    assert (cli_only_dir / "transfuse.exe").is_file()
    assert not (cli_only_dir / "transfuse-gui.exe").exists()

    # Tampered archive must fail SHA-256 check
    bad_dir = work / "win-bad"
    archive = feed_dir / f"releases/v0.1.0/transfuse-{target}.zip"
    orig = archive.read_bytes()
    try:
        archive.write_bytes(orig + b"tampered")
        res = subprocess.run(
            [
                shell,
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(install_ps1),
                "-BaseUrl",
                base_url,
                "-InstallDir",
                str(bad_dir),
                "-NoModifyPath",
                "-NoShortcut",
            ],
            capture_output=True,
            text=True,
        )
        assert res.returncode != 0, "Expected SHA-256 mismatch failure"
        assert not (bad_dir / "transfuse.exe").exists()
    finally:
        archive.write_bytes(orig)

    print(f"ok: install.ps1 passed all checks ({target})")


def main():
    target = detect_target()
    with tempfile.TemporaryDirectory(prefix="transfuse-inst-test-") as td:
        work = Path(td)
        feed_dir, _ = build_fixture(work, target)
        httpd, base_url = start_server(feed_dir)
        try:
            if target.startswith("windows-"):
                test_windows(work, base_url, feed_dir, target)
            else:
                test_unix(work, base_url, feed_dir, target)
        finally:
            httpd.shutdown()
            httpd.server_close()


if __name__ == "__main__":
    main()
