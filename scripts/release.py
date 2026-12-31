#!/usr/bin/env python3
"""Package and Ed25519-sign transfuse static release feeds (zero external dependencies).

Usage:
  1) Generate a release signing keypair once:
       python3 scripts/release.py keygen --out release.key
     Copy the printed UPDATE_PUBKEY_HEX into gui/client/src/version.blood.

  2) Package one or more platform builds into dist/:
       python3 scripts/release.py package \\
         --version 0.1.0 \\
         --key release.key \\
         --out dist \\
         --target linux-x86_64 \\
         --cli ./transfuse \\
         --gui ./gui/transfuse-gui \\
         --base-url https://transfuse-releases.dstyv.lol

  3) Once all targets are packaged, promote releases/v<ver>/manifest.json to stable.json:
       python3 scripts/release.py promote --version 0.1.0 --key release.key --out dist

  4) Upload dist/releases/ first, then dist/stable.json + dist/stable.json.sig to Cloudflare R2.
"""

import argparse
import datetime
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import struct
import subprocess
import sys
import tarfile
import zipfile

SEMVER_RE = re.compile(r"^(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)\.(?:0|[1-9]\d*)(?:-[0-9A-Za-z.-]+)?$")
WIN_ICO_MAX_BYTES = 4_194_304
WIN_ICO_MAX_ENTRIES = 64
WIN_PNG_IHDR_PREFIX = b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR"
DEFAULT_MANIFESTS = ("package.blood", "gui/package.blood")
# License texts of the native code linked into the transfuse CLI binary.
LICENSES_DIR = Path(__file__).resolve().parent.parent / "licenses"

# --- Minimal RFC 8032 Ed25519 implementation (pure Python stdlib) ---
_B = 256
_Q = 2**255 - 19
_L = 2**252 + 27742317777372353535851937790883648493
_D = -121665 * pow(121666, _Q - 2, _Q) % _Q
_I = pow(2, (_Q - 1) // 4, _Q)


def _xrecover(y):
    xx = (y * y - 1) * pow(_D * y * y + 1, _Q - 2, _Q)
    x = pow(xx, (_Q + 3) // 8, _Q)
    if (x * x - xx) % _Q != 0:
        x = (x * _I) % _Q
    if x % 2 != 0:
        x = _Q - x
    return x


_BY = 4 * pow(5, _Q - 2, _Q) % _Q
_BX = _xrecover(_BY)
_BASE = (_BX % _Q, _BY % _Q, 1, (_BX * _BY) % _Q)


def _ed_add(p, q):
    x1, y1, z1, t1 = p
    x2, y2, z2, t2 = q
    a = ((y1 - x1) * (y2 - x2)) % _Q
    b = ((y1 + x1) * (y2 + x2)) % _Q
    c = (t1 * 2 * _D * t2) % _Q
    d = (z1 * 2 * z2) % _Q
    e = (b - a) % _Q
    f = (d - c) % _Q
    g = (d + c) % _Q
    h = (b + a) % _Q
    return ((e * f) % _Q, (g * h) % _Q, (f * g) % _Q, (e * h) % _Q)


def _ed_mul(p, e):
    res = (0, 1, 1, 0)
    cur = p
    while e > 0:
        if e & 1:
            res = _ed_add(res, cur)
        cur = _ed_add(cur, cur)
        e >>= 1
    return res


def _ed_encode(p):
    x, y, z, _ = p
    zi = pow(z, _Q - 2, _Q)
    x = (x * zi) % _Q
    y = (y * zi) % _Q
    return (y | ((x & 1) << 255)).to_bytes(32, "little")


def _ed_clamp(h):
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= 1 << 254
    return a


def ed25519_public(seed: bytes) -> bytes:
    assert len(seed) == 32
    h = hashlib.sha512(seed).digest()
    return _ed_encode(_ed_mul(_BASE, _ed_clamp(h)))


def ed25519_sign(seed: bytes, message: bytes) -> bytes:
    assert len(seed) == 32
    h = hashlib.sha512(seed).digest()
    a = _ed_clamp(h)
    pub = _ed_encode(_ed_mul(_BASE, a))
    r = int.from_bytes(hashlib.sha512(h[32:] + message).digest(), "little") % _L
    R = _ed_encode(_ed_mul(_BASE, r))
    k = int.from_bytes(hashlib.sha512(R + pub + message).digest(), "little") % _L
    S = (r + k * a) % _L
    return R + S.to_bytes(32, "little")


def validate_version(raw: str) -> str:
    version = raw.strip().lstrip("v")
    if not SEMVER_RE.fullmatch(version):
        raise SystemExit(f"Invalid semver version: {raw!r}")
    return version


def load_seed(path: Path) -> bytes:
    raw = path.read_bytes()
    if len(raw) == 32:
        return raw
    text = raw.decode("utf-8").strip()
    if len(text) == 64:
        return bytes.fromhex(text)
    raise SystemExit(f"Key file {path} must be 32 raw bytes or 64 hex chars.")


def load_seed_arg(key_path: str) -> bytes:
    env_key = os.environ.get("RELEASE_SIGNING_KEY", "").strip()
    if key_path == "-" or (not key_path and env_key):
        if len(env_key) != 64:
            raise SystemExit("RELEASE_SIGNING_KEY must be a 64-char hex Ed25519 seed.")
        return bytes.fromhex(env_key)
    return load_seed(Path(key_path))


def license_files() -> list[Path]:
    files = sorted(LICENSES_DIR.glob("*"))
    if not files:
        raise SystemExit(f"Missing third-party license files in {LICENSES_DIR}")
    return files


def make_tar_gz(
    binary_path: Path,
    archive_name: str,
    out_path: Path,
    licenses: list[Path] | None = None,
) -> tuple[int, str]:
    entries = [(archive_name, binary_path, 0o755)]
    entries += [(f"licenses/{path.name}", path, 0o644) for path in licenses or ()]
    buf = io.BytesIO()
    with gzip.GzipFile(filename="", mode="wb", fileobj=buf, mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.USTAR_FORMAT) as tf:
            for name, path, mode in entries:
                data = path.read_bytes()
                info = tarfile.TarInfo(name=name)
                info.size = len(data)
                info.mode = mode
                info.mtime = 0
                info.uid = 0
                info.gid = 0
                info.uname = ""
                info.gname = ""
                tf.addfile(info, io.BytesIO(data))
    archive_bytes = buf.getvalue()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(archive_bytes)
    return len(archive_bytes), hashlib.sha256(archive_bytes).hexdigest()


def make_zip(
    binary_path: Path,
    archive_name: str,
    out_path: Path,
    extra_files: list[Path] | None = None,
    licenses: list[Path] | None = None,
) -> tuple[int, str]:
    data = binary_path.read_bytes()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        info = zipfile.ZipInfo(filename=archive_name, date_time=(1980, 1, 1, 0, 0, 0))
        info.compress_type = zipfile.ZIP_DEFLATED
        info.external_attr = 0o100755 << 16
        zf.writestr(info, data)
        seen_names = {archive_name}
        for extra_path in extra_files or ():
            extra_path = Path(extra_path)
            if extra_path.is_symlink() or not extra_path.is_file():
                raise SystemExit(f"Missing or invalid extra file: {extra_path}")
            extra_name = extra_path.name
            if not extra_name:
                raise SystemExit(f"Invalid extra file path: {extra_path}")
            if extra_name in seen_names:
                raise SystemExit(f"Duplicate archive entry name: {extra_name}")
            seen_names.add(extra_name)
            extra_info = zipfile.ZipInfo(filename=extra_name, date_time=(1980, 1, 1, 0, 0, 0))
            extra_info.compress_type = zipfile.ZIP_DEFLATED
            extra_mode = 0o100755 if extra_name.lower().endswith(".exe") else 0o100644
            extra_info.external_attr = extra_mode << 16
            zf.writestr(extra_info, extra_path.read_bytes())
        for path in licenses or ():
            info = zipfile.ZipInfo(filename=f"licenses/{path.name}", date_time=(1980, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            zf.writestr(info, path.read_bytes())
    archive_bytes = buf.getvalue()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_bytes(archive_bytes)
    return len(archive_bytes), hashlib.sha256(archive_bytes).hexdigest()


def cmd_keygen(args):
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    seed = os.urandom(32)
    pub = ed25519_public(seed)
    flags = os.O_WRONLY | os.O_CREAT | (os.O_TRUNC if args.force else os.O_EXCL)
    try:
        fd = os.open(str(out), flags, 0o600)
    except FileExistsError:
        raise SystemExit(f"{out} already exists (use --force to overwrite).")
    with os.fdopen(fd, "w", encoding="utf-8") as fh:
        fh.write(seed.hex() + "\n")
    os.chmod(out, 0o600)
    print(f"Wrote private seed to {out} (mode 0600 — keep secret, never commit).")
    print(f'UPDATE_PUBKEY_HEX = "{pub.hex()}"')


def validate_ico_file(path: Path) -> bytes:
    if path.is_symlink():
        raise SystemExit(f"Windows icon {path} must be a regular file, not a symlink.")
    if not path.is_file():
        raise SystemExit(f"Missing Windows icon file: {path}")
    raw = path.read_bytes()
    if len(raw) > WIN_ICO_MAX_BYTES:
        raise SystemExit(f"Windows icon {path} exceeds {WIN_ICO_MAX_BYTES} bytes ({len(raw)} bytes).")
    if len(raw) < 6:
        raise SystemExit(f"Windows icon {path} has truncated ICONDIR header.")
    reserved, icon_type, count = struct.unpack_from("<HHH", raw, 0)
    if reserved != 0 or icon_type != 1 or count == 0 or count > WIN_ICO_MAX_ENTRIES:
        raise SystemExit(
            f"Windows icon {path} has invalid ICONDIR header (reserved={reserved}, type={icon_type}, count={count})."
        )
    dir_end = 6 + count * 16
    if len(raw) < dir_end:
        raise SystemExit(f"Windows icon {path} has truncated ICONDIRENTRY table.")
    total_payload = 0
    for i in range(count):
        _, _, _, _, _, _, size, offset = struct.unpack_from("<BBBBHHII", raw, 6 + i * 16)
        if size == 0 or offset < dir_end or offset + size > len(raw):
            raise SystemExit(f"Windows icon {path} entry {i} has invalid range (offset={offset}, size={size}).")
        total_payload += size
        if total_payload > WIN_ICO_MAX_BYTES:
            raise SystemExit(f"Windows icon {path} total payload exceeds {WIN_ICO_MAX_BYTES} bytes.")
        payload = raw[offset : offset + size]
        is_png = len(payload) >= 33 and payload[:16] == WIN_PNG_IHDR_PREFIX
        dib_hdr = struct.unpack_from("<I", payload, 0)[0] if len(payload) >= 4 else 0
        is_dib = dib_hdr in (12, 40, 52, 56, 108, 124) and len(payload) >= dib_hdr
        if not (is_png or is_dib):
            raise SystemExit(f"Windows icon {path} entry {i} is neither a valid PNG nor a valid DIB.")
    return raw


def validate_icns_file(path: Path) -> bytes:
    if path.is_symlink() or not path.is_file():
        raise SystemExit(f"Missing or invalid macOS icon file: {path}")
    raw = path.read_bytes()
    if len(raw) < 16 or raw[:4] != b"icns":
        raise SystemExit(f"Invalid ICNS header in {path}")
    total_len = struct.unpack_from(">I", raw, 4)[0]
    if total_len != len(raw):
        raise SystemExit(f"ICNS length mismatch in {path}: header={total_len}, actual={len(raw)}")
    pos = 8
    seen_tags = set()
    while pos < len(raw):
        if pos + 8 > len(raw):
            raise SystemExit(f"Truncated ICNS chunk in {path}")
        tag = raw[pos : pos + 4]
        clen = struct.unpack_from(">I", raw, pos + 4)[0]
        if clen < 8 or pos + clen > len(raw):
            raise SystemExit(f"Invalid ICNS chunk {tag!r} in {path}")
        payload = raw[pos + 8 : pos + clen]
        if not payload.startswith(WIN_PNG_IHDR_PREFIX):
            raise SystemExit(f"ICNS chunk {tag!r} in {path} is not a PNG image")
        seen_tags.add(tag)
        pos += clen
    for req in (b"icp4", b"icp5", b"ic07", b"ic08", b"ic09", b"ic10"):
        if req not in seen_tags:
            raise SystemExit(f"ICNS {path} missing required chunk {req!r}")
    return raw


def verify_installer_asset_hashes(install_sh: Path, icon_svg: Path, icon_icns: Path):
    if not install_sh.is_file():
        return
    text = install_sh.read_text(encoding="utf-8")
    for var_name, asset_path in (("ICON_SVG_SHA256", icon_svg), ("ICON_ICNS_SHA256", icon_icns)):
        m = re.search(rf'(?m)^{var_name}="([0-9a-f]{{64}})"', text)
        if not m:
            raise SystemExit(f"Missing {var_name} in {install_sh}")
        actual = hashlib.sha256(asset_path.read_bytes()).hexdigest()
        if m.group(1) != actual:
            raise SystemExit(f"{var_name} in {install_sh} ({m.group(1)}) does not match {asset_path} ({actual})")


def verify_package_manifests(manifest_paths: list[str], expected_version: str):
    seen_icon: tuple[Path, bytes] | None = None
    for raw_path in manifest_paths:
        manifest_path = Path(raw_path)
        if not manifest_path.is_file():
            raise SystemExit(f"Missing package manifest: {manifest_path}")
        text = manifest_path.read_text(encoding="utf-8")
        m_ver = re.search(r'(?m)^\s*version:\s*"([^"]*)"', text)
        if not m_ver:
            raise SystemExit(f"Could not find version in {manifest_path}")
        actual_ver = m_ver.group(1)
        if actual_ver != expected_version:
            raise SystemExit(
                f"Package version mismatch in {manifest_path}: manifest has {actual_ver!r}, expected {expected_version!r}"
            )
        m_win = re.search(r'windows:\s*Windows\s*\{([^}]*)\}', text, re.DOTALL)
        if m_win:
            m_icon = re.search(r'icon:\s*"([^"]*)"', m_win.group(1))
            if m_icon:
                rel_icon = m_icon.group(1)
                icon_path = manifest_path.parent / rel_icon
                icon_bytes = validate_ico_file(icon_path)
                if seen_icon is None:
                    seen_icon = (icon_path, icon_bytes)
                elif icon_bytes != seen_icon[1]:
                    raise SystemExit(
                        f"Windows icon mismatch: {icon_path} differs from {seen_icon[0]}."
                    )


def cmd_verify_manifests(args):
    text = Path(args.version_file).read_text(encoding="utf-8")
    m_ver = re.search(r'pub const APP_VERSION:\s*str\s*=\s*"([^"]*)"', text)
    if not m_ver:
        raise SystemExit(f"Could not find APP_VERSION in {args.version_file}")
    expected = validate_version(args.version) if args.version else validate_version(m_ver.group(1))
    if m_ver.group(1) != expected:
        raise SystemExit(
            f"APP_VERSION mismatch: {args.version_file} has {m_ver.group(1)!r}, expected {expected!r}"
        )
    manifests = args.manifests if args.manifests else list(DEFAULT_MANIFESTS)
    verify_package_manifests(manifests, expected)
    validate_icns_file(Path("assets/Transfuse.icns"))
    verify_installer_asset_hashes(Path("scripts/install.sh"), Path("assets/icon.svg"), Path("assets/Transfuse.icns"))
    print(f"Verified version {expected}, Windows/macOS icons, and installer asset hashes across {args.version_file}, {', '.join(manifests)}.")


def bump_version(version: str, bump: str) -> str:
    core = version.split("-", 1)[0]
    parts = core.split(".")
    if len(parts) != 3 or not all(part.isdigit() for part in parts):
        raise SystemExit(f"Cannot bump non-numeric semver version: {version!r}")
    major, minor, patch = (int(part) for part in parts)
    if bump == "major":
        return f"{major + 1}.0.0"
    if bump == "minor":
        return f"{major}.{minor + 1}.0"
    if bump == "patch":
        return f"{major}.{minor}.{patch + 1}"
    raise SystemExit(f"Unsupported bump level: {bump!r}")


def update_version_file(path: Path, version: str):
    if not path.is_file():
        raise SystemExit(f"Missing version file: {path}")
    text = path.read_text(encoding="utf-8")
    updated, count = re.subn(
        r'(?m)(pub const APP_VERSION:\s*str\s*=\s*")([^"]*)(")',
        lambda m: f"{m.group(1)}{version}{m.group(3)}",
        text,
        count=1,
    )
    if count != 1:
        raise SystemExit(f"Could not find APP_VERSION in {path}")
    path.write_text(updated, encoding="utf-8")


def update_package_manifest(path: Path, version: str):
    if not path.is_file():
        raise SystemExit(f"Missing package manifest: {path}")
    text = path.read_text(encoding="utf-8")
    updated, count = re.subn(
        r'(?m)^(\s*version:\s*")([^"]*)(")',
        lambda m: f"{m.group(1)}{version}{m.group(3)}",
        text,
        count=1,
    )
    if count != 1:
        raise SystemExit(f"Could not find version in {path}")
    path.write_text(updated, encoding="utf-8")


def cmd_set_version(args):
    version_file = Path(args.version_file)
    manifests = args.manifests if args.manifests else list(DEFAULT_MANIFESTS)
    if args.bump and args.version:
        raise SystemExit("Pass either an explicit version or --bump, not both.")
    if args.bump:
        if not version_file.is_file():
            raise SystemExit(f"Missing version file: {version_file}")
        text = version_file.read_text(encoding="utf-8")
        m_ver = re.search(r'pub const APP_VERSION:\s*str\s*=\s*"([^"]*)"', text)
        if not m_ver:
            raise SystemExit(f"Could not find APP_VERSION in {version_file}")
        version = bump_version(validate_version(m_ver.group(1)), args.bump)
    elif args.version:
        version = validate_version(args.version)
    else:
        raise SystemExit("Provide a version (X.Y.Z) or --bump patch|minor|major.")

    update_version_file(version_file, version)
    for raw_path in manifests:
        update_package_manifest(Path(raw_path), version)
    verify_package_manifests(manifests, version)

    text = version_file.read_text(encoding="utf-8")
    m_ver = re.search(r'pub const APP_VERSION:\s*str\s*=\s*"([^"]*)"', text)
    if not m_ver or m_ver.group(1) != version:
        raise SystemExit(f"APP_VERSION mismatch after update in {version_file}")
    print(f"Updated version to {version} in {version_file}, {', '.join(manifests)}.")


def cmd_verify_source(args):
    version = validate_version(args.version)
    seed = load_seed_arg(args.key)
    expected_pub = ed25519_public(seed).hex()
    text = Path(args.version_file).read_text(encoding="utf-8")
    m_ver = re.search(r'pub const APP_VERSION:\s*str\s*=\s*"([^"]*)"', text)
    m_pub = re.search(r'pub const UPDATE_PUBKEY_HEX:\s*str\s*=\s*"([^"]*)"', text)
    if not m_ver:
        raise SystemExit(f"Could not find APP_VERSION in {args.version_file}")
    if not m_pub:
        raise SystemExit(f"Could not find UPDATE_PUBKEY_HEX in {args.version_file}")
    actual_ver = m_ver.group(1)
    actual_pub = m_pub.group(1).strip().lower()
    if actual_ver != version:
        raise SystemExit(f"APP_VERSION mismatch: source has {actual_ver!r}, tag/release expects {version!r}")
    if not actual_pub:
        raise SystemExit("UPDATE_PUBKEY_HEX is empty; paste the release public key into version.blood before releasing.")
    if actual_pub != expected_pub:
        raise SystemExit(f"UPDATE_PUBKEY_HEX ({actual_pub[:16]}...) does not match RELEASE_SIGNING_KEY ({expected_pub[:16]}...).")
    manifests = args.manifests if args.manifests is not None else list(DEFAULT_MANIFESTS)
    verify_package_manifests(manifests, version)
    print(f"Verified {args.version_file} and {', '.join(manifests)}: APP_VERSION={actual_ver}, UPDATE_PUBKEY_HEX={actual_pub[:16]}...")


def verify_binary_version(binary_path: Path, expected_version: str, expected_target: str, is_gui: bool):
    flag = ["--version", "--json"] if is_gui else ["version", "--json"]
    out = subprocess.check_output([str(binary_path.resolve()), *flag], text=True, timeout=10)
    info = json.loads(out)
    if info.get("version") != expected_version:
        raise SystemExit(f"{binary_path} reported version {info.get('version')!r}, expected {expected_version!r}")
    if info.get("target") and info.get("target") != expected_target:
        raise SystemExit(f"{binary_path} reported target {info.get('target')!r}, expected {expected_target!r}")


def cmd_package(args):
    version = validate_version(args.version)
    seed = load_seed_arg(args.key)
    pub_hex = ed25519_public(seed).hex()
    out_root = Path(args.out)
    rel_dir = out_root / "releases" / f"v{version}"
    rel_dir.mkdir(parents=True, exist_ok=True)

    is_win = args.target.startswith("windows-")
    cli_bin = "transfuse.exe" if is_win else "transfuse"
    gui_bin = "transfuse-gui.exe" if is_win else "transfuse-gui"

    cli_path = Path(args.cli)
    if args.verify_binary:
        verify_binary_version(cli_path, version, args.target, is_gui=False)

    extra_files = [Path(p) for p in (getattr(args, "extra_file", None) or [])]
    if extra_files and not is_win:
        raise SystemExit("--extra-file is only supported for windows-* (zip) targets.")

    ext = "zip" if is_win else "tar.gz"
    pack = make_zip if is_win else make_tar_gz

    cli_rel = f"releases/v{version}/transfuse-{args.target}.{ext}"
    if is_win:
        cli_size, cli_sha = make_zip(cli_path, cli_bin, out_root / cli_rel, extra_files, license_files())
    else:
        cli_size, cli_sha = make_tar_gz(cli_path, cli_bin, out_root / cli_rel, license_files())
    target_entry = {
        "cli": {"path": cli_rel, "size": cli_size, "sha256": cli_sha}
    }

    if args.gui:
        gui_path = Path(args.gui)
        if args.verify_binary:
            verify_binary_version(gui_path, version, args.target, is_gui=True)
        gui_rel = f"releases/v{version}/transfuse-gui-{args.target}.{ext}"
        gui_size, gui_sha = pack(gui_path, gui_bin, out_root / gui_rel)
        target_entry["gui"] = {"path": gui_rel, "size": gui_size, "sha256": gui_sha}

    manifest_path = rel_dir / "manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    else:
        notes_url = args.notes_url or f"https://github.com/ytsdv/transfuse/releases/tag/v{version}"
        manifest = {
            "schema": 1,
            "channel": "stable",
            "version": version,
            "min_protocol": 1,
            "published_at": datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "notes_url": notes_url,
            "targets": {},
        }

    manifest["targets"][args.target] = target_entry
    payload = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")
    sig_hex = (ed25519_sign(seed, payload).hex() + "\n").encode("utf-8")

    manifest_path.write_bytes(payload)
    (rel_dir / "manifest.json.sig").write_bytes(sig_hex)

    if args.publish_stable:
        (out_root / "stable.json").write_bytes(payload)
        (out_root / "stable.json.sig").write_bytes(sig_hex)

    sums = []
    for _, entry in sorted(manifest["targets"].items()):
        for kind in ("cli", "gui"):
            if kind in entry:
                art = entry[kind]
                sums.append(f"{art['sha256']}  {Path(art['path']).name}")
    (rel_dir / "SHA256SUMS").write_text("\n".join(sums) + "\n", encoding="utf-8")

    print(f"Packaged transfuse v{version} for {args.target} (pubkey {pub_hex[:16]}...)")
    print(f"  Manifest: {manifest_path}")


def cmd_promote(args):
    version = validate_version(args.version)
    if "-" in version and not args.allow_prerelease:
        raise SystemExit(f"Refusing to promote prerelease version {version!r} to stable.json (pass --allow-prerelease to override).")
    seed = load_seed_arg(args.key)
    out_root = Path(args.out)
    rel_dir = out_root / "releases" / f"v{version}"
    manifest_path = rel_dir / "manifest.json"
    if not manifest_path.is_file():
        raise SystemExit(f"Missing {manifest_path}; run package first.")
    payload = manifest_path.read_bytes()
    manifest = json.loads(payload.decode("utf-8"))
    if manifest.get("version") != version or not manifest.get("targets"):
        raise SystemExit("Manifest is empty or has unexpected version.")
    sig_hex = (ed25519_sign(seed, payload).hex() + "\n").encode("utf-8")
    (rel_dir / "manifest.json.sig").write_bytes(sig_hex)
    (out_root / "stable.json").write_bytes(payload)
    (out_root / "stable.json.sig").write_bytes(sig_hex)
    print(f"Promoted v{version} ({', '.join(sorted(manifest['targets']))}) to {out_root / 'stable.json'}")


def main():
    parser = argparse.ArgumentParser(description="Build and sign transfuse release feeds.")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_key = sub.add_parser("keygen", help="Generate an Ed25519 signing seed")
    p_key.add_argument("--out", required=True, help="Output seed file path")
    p_key.add_argument("--force", action="store_true", help="Overwrite existing key file")
    p_key.set_defaults(func=cmd_keygen)

    p_man = sub.add_parser("verify-manifests", help="Verify version.blood, package.blood manifests, and Windows .ico files match")
    p_man.add_argument("--version", default="", help="Optional expected semver (defaults to APP_VERSION)")
    p_man.add_argument("--version-file", default="gui/client/src/version.blood")
    p_man.add_argument("--manifests", nargs="*", default=None, help="Package manifests to check (default: package.blood gui/package.blood)")
    p_man.set_defaults(func=cmd_verify_manifests)

    p_ver = sub.add_parser("verify-source", help="Verify version.blood and package manifests match release version and signing key")
    p_ver.add_argument("--version", required=True, help="Expected semver (e.g. 0.1.0)")
    p_ver.add_argument("--key", default="", help="Ed25519 private seed file (or omit to read RELEASE_SIGNING_KEY)")
    p_ver.add_argument("--version-file", default="gui/client/src/version.blood")
    p_ver.add_argument("--manifests", nargs="*", default=None, help="Package manifests to check (default: package.blood gui/package.blood)")
    p_ver.set_defaults(func=cmd_verify_source)

    p_set = sub.add_parser("set-version", help="Update version.blood and package manifests in lockstep")
    p_set.add_argument("version", nargs="?", default="", help="New semver version (e.g. 0.1.5)")
    p_set.add_argument("--bump", choices=("patch", "minor", "major"), default="", help="Increment current version from version.blood")
    p_set.add_argument("--version-file", default="gui/client/src/version.blood")
    p_set.add_argument("--manifests", nargs="*", default=None, help="Package manifests to update (default: package.blood gui/package.blood)")
    p_set.set_defaults(func=cmd_set_version)

    p_pkg = sub.add_parser("package", help="Package binaries and sign release manifests")
    p_pkg.add_argument("--version", required=True, help="Release semver (e.g. 0.1.0)")
    p_pkg.add_argument("--key", default="", help="Ed25519 private seed file (or omit to read RELEASE_SIGNING_KEY)")
    p_pkg.add_argument("--out", default="dist", help="Output feed directory")
    p_pkg.add_argument("--target", required=True, help="Target triple (e.g. linux-x86_64, macos-arm64)")
    p_pkg.add_argument("--cli", required=True, help="Path to built transfuse binary")
    p_pkg.add_argument("--gui", default="", help="Optional path to built transfuse-gui binary")
    p_pkg.add_argument(
        "--extra-file",
        action="append",
        default=[],
        metavar="PATH",
        help="Extra file to place at the root of the CLI .zip (Windows targets only; repeatable, e.g. vcruntime140.dll)",
    )
    p_pkg.add_argument("--base-url", default="https://transfuse-releases.dstyv.lol")
    p_pkg.add_argument("--notes-url", default="")
    p_pkg.add_argument("--verify-binary", action="store_true", help="Run the built binary to verify version and target")
    p_pkg.add_argument("--publish-stable", action="store_true", help="Also write top-level stable.json + .sig immediately")
    p_pkg.set_defaults(func=cmd_package)

    p_prom = sub.add_parser("promote", help="Promote a packaged multi-target release to stable.json")
    p_prom.add_argument("--version", required=True, help="Release semver (e.g. 0.1.0)")
    p_prom.add_argument("--key", default="", help="Ed25519 private seed file (or omit to read RELEASE_SIGNING_KEY)")
    p_prom.add_argument("--out", default="dist", help="Output feed directory")
    p_prom.add_argument("--allow-prerelease", action="store_true", help="Allow promoting prerelease semver tags")
    p_prom.set_defaults(func=cmd_promote)

    args = parser.parse_args()
    args.func(args)


if __name__ == "__main__":
    main()
