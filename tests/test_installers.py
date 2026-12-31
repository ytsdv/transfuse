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


def check_archive_licenses(feed_dir: Path, target: str):
    """The CLI archive carries the AWS-LC and Argon2 texts; the GUI archive links neither."""
    names = ("LICENSE.argon2", "LICENSE.aws-lc", "NOTICE.aws-lc")
    release = feed_dir / "releases/v0.1.0"
    suffix, exe = ("zip", ".exe") if target.startswith("windows-") else ("tar.gz", "")
    for name, expected in (("transfuse", names), ("transfuse-gui", ())):
        out = feed_dir.parent / f"unpacked-{name}"
        shutil.unpack_archive(release / f"{name}-{target}.{suffix}", out)
        files = sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file())
        assert files == sorted([name + exe, *(f"licenses/{n}" for n in expected)]), files
        for n in expected:
            assert (out / "licenses" / n).read_bytes() == (ROOT / "licenses" / n).read_bytes()
    print(f"ok: release archives carry the third-party licenses ({target})")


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
        cli.write_text(
            "#!/bin/sh\n"
            "if [ \"${1:-}\" = \"daemon\" ] && [ \"${2:-}\" = \"install\" ]; then\n"
            "  : > \"${HOME}/.transfuse-daemon-installed\"\n"
            "  exit 0\n"
            "fi\n"
            "echo transfuse-0.1.0\n",
            encoding="utf-8",
        )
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
    check_archive_licenses(feed_dir, target)

    # Mirror desktop assets uploaded to R2
    assets_dir = feed_dir / "assets"
    assets_dir.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(ROOT / "assets/icon.svg", assets_dir / "icon.svg")
    shutil.copyfile(ROOT / "assets/Transfuse.icns", assets_dir / "Transfuse.icns")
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


def test_packaging_scripts():
    if os.name == "nt":
        return
    for shell, script in (
        ("sh", ROOT / "scripts/install.sh"),
        ("bash", ROOT / "scripts/package-linux.sh"),
        ("sh", ROOT / ".github/linux-ui.sh"),
        ("bash", ROOT / "scripts/snap-all.sh"),
    ):
        subprocess.run([shell, "-n", str(script)], check=True)

    package_script = ROOT / "scripts/package-linux.sh"
    assert os.access(package_script, os.X_OK), "scripts/package-linux.sh must be executable"
    help_out = subprocess.check_output([str(package_script), "--help"], text=True)
    assert "Usage:" in help_out and "--formats" in help_out, help_out
    print("ok: packaging scripts syntax and help passed")


def test_unix(work: Path, base_url: str, feed_dir: Path, target: str):
    install_sh = ROOT / "scripts/install.sh"

    # 1. Default install behavior + PATH RC update + idempotent re-run
    home1 = work / "home1"
    home1.mkdir()
    install_dir1 = home1 / ".local/bin"
    xdg1 = home1 / ".local/share"
    app_dir1 = home1 / "Applications"
    env1 = os.environ.copy()
    env1.update({
        "HOME": str(home1),
        "XDG_DATA_HOME": str(xdg1),
        "SHELL": "/bin/zsh",
        "PATH": "/usr/bin:/bin",
    })

    if target == "macos-arm64":
        # macOS default installs ~/Applications/Transfuse.app + symlink in ~/.local/bin/transfuse
        out = subprocess.check_output(
            ["sh", str(install_sh), "--base-url", base_url, "--dir", str(install_dir1), "--app-dir", str(app_dir1)],
            env=env1,
            text=True,
        )
        assert "Installed transfuse v0.1.0" in out, out
        assert "Sync daemon installed and started" in out, out
        assert (home1 / ".transfuse-daemon-installed").is_file()
        bundle = app_dir1 / "Transfuse.app"
        assert (bundle / "Contents/MacOS/transfuse").is_file()
        assert (bundle / "Contents/MacOS/transfuse-gui").is_file()
        assert (bundle / "Contents/Resources/Transfuse.icns").is_file()
        plist = (bundle / "Contents/Info.plist").read_text(encoding="utf-8")
        assert "<string>0.1.0</string>" in plist and "<string>Transfuse</string>" in plist
        assert (install_dir1 / "transfuse").is_symlink()
        assert (install_dir1 / "transfuse").resolve() == (bundle / "Contents/MacOS/transfuse").resolve()
        assert not (install_dir1 / "transfuse-gui").exists()
        assert subprocess.check_output([str(install_dir1 / "transfuse")], text=True).strip() == "transfuse-0.1.0"
        assert subprocess.check_output([str(bundle / "Contents/MacOS/transfuse-gui")], text=True).strip() == "transfuse-gui-0.1.0"
    else:
        # Headless Linux (no DISPLAY/WAYLAND_DISPLAY/XDG_CURRENT_DESKTOP) defaults to CLI-only
        for var in ("DISPLAY", "WAYLAND_DISPLAY", "XDG_CURRENT_DESKTOP"):
            env1.pop(var, None)
        out = subprocess.check_output(
            ["sh", str(install_sh), "--base-url", base_url, "--dir", str(install_dir1)],
            env=env1,
            text=True,
        )
        assert "Installed transfuse v0.1.0" in out, out
        assert "Sync daemon installed and started" in out, out
        assert (home1 / ".transfuse-daemon-installed").is_file()
        assert (install_dir1 / "transfuse").is_file()
        assert not (install_dir1 / "transfuse-gui").exists()
        assert not (xdg1 / "applications/transfuse.desktop").exists()
        assert subprocess.check_output([str(install_dir1 / "transfuse")], text=True).strip() == "transfuse-0.1.0"

        # Linux desktop session (WAYLAND_DISPLAY set) installs CLI + GUI + .desktop + icon by default
        env_desktop = dict(env1, WAYLAND_DISPLAY="wayland-0")
        out_gui = subprocess.check_output(
            ["sh", str(install_sh), "--base-url", base_url, "--dir", str(install_dir1)],
            env=env_desktop,
            text=True,
        )
        assert "transfuse.desktop" in out_gui, out_gui
        assert (install_dir1 / "transfuse-gui").is_file()
        assert subprocess.check_output([str(install_dir1 / "transfuse-gui")], text=True).strip() == "transfuse-gui-0.1.0"
        desktop = (xdg1 / "applications/transfuse.desktop").read_text(encoding="utf-8")
        assert "StartupWMClass=transfuse" in desktop and "Icon=transfuse" in desktop
        assert (xdg1 / "icons/hicolor/scalable/apps/transfuse.svg").is_file()

    zshrc = (home1 / ".zshrc").read_text(encoding="utf-8")
    assert str(install_dir1) in zshrc

    # Re-running should not duplicate the PATH line in ~/.zshrc
    subprocess.check_call(
        ["sh", str(install_sh), "--base-url", base_url, "--dir", str(install_dir1), "--app-dir", str(app_dir1)],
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
    for tool in ("sh", "uname", "curl", "wget", "tar", "gzip", "awk", "sed", "mktemp", "mkdir", "cp", "mv", "rm", "ln", "touch", "chmod", "basename", "dirname", "grep", "sha256sum", "shasum", "openssl", "xattr"):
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
            "--app-dir",
            str(home2 / "Applications"),
            "--cli-only",
            "--no-daemon",
            "--no-modify-path",
        ],
        env=env2,
        stdout=subprocess.DEVNULL,
    )
    assert (install_dir2 / "transfuse").is_file() and not (install_dir2 / "transfuse").is_symlink()
    assert not (home2 / ".transfuse-daemon-installed").exists()
    assert not (install_dir2 / "transfuse-gui").exists()
    assert not (home2 / "Applications/Transfuse.app").exists()
    assert not (home2 / ".bashrc").exists()

    # 3. SHA-256 mismatch must fail without installing the tampered binary
    bad_dir = work / "home3/bin"
    archive = feed_dir / f"releases/v0.1.0/transfuse-{target}.tar.gz"
    orig = archive.read_bytes()
    try:
        archive.write_bytes(orig + b"tampered")
        res = subprocess.run(
            ["sh", str(install_sh), "--base-url", base_url, "--dir", str(bad_dir), "--cli-only", "--no-modify-path"],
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
                    "-NoRegister",
                    "-NoDaemon",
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
            "-NoRegister",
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
                "-NoRegister",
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
    test_packaging_scripts()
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
