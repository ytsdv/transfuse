#!/usr/bin/env bash
# Package Linux x86_64 transfuse CLI + GUI binaries as AppImage, .deb, and .rpm.
#
# Usage:
#   scripts/package-linux.sh [--formats deb,rpm,appimage] <cli-bin> <gui-bin> <output-dir>
#
# Reads optional TRANSFUSE_VERSION (default: version in package.blood). Writes into
# <output-dir>:
#   transfuse-<version>-linux-x64.AppImage
#   transfuse-<version>-linux-x64.deb
#   transfuse-<version>-linux-x64.rpm
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: scripts/package-linux.sh [--formats deb,rpm,appimage] <cli-bin> <gui-bin> <output-dir>

Package the transfuse CLI and desktop GUI binaries for Linux x86_64.

Options:
  --formats LIST   Comma-separated package formats: appimage,deb,rpm
                   (default: appimage,deb,rpm)
  -h, --help       Show this help message

Environment:
  TRANSFUSE_VERSION  Override the release version (default: version in package.blood)

Outputs:
  <output-dir>/transfuse-<version>-linux-x64.AppImage
  <output-dir>/transfuse-<version>-linux-x64.deb
  <output-dir>/transfuse-<version>-linux-x64.rpm
EOF
}

die() {
  printf 'package-linux.sh: %s\n' "$*" >&2
  exit 1
}

formats="appimage,deb,rpm"
while [ "$#" -gt 0 ]; do
  case "$1" in
    --formats)
      [ "$#" -ge 2 ] || die "--formats requires an argument"
      formats="$2"
      shift 2
      ;;
    --formats=*)
      formats="${1#--formats=}"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    --)
      shift
      break
      ;;
    -)
      break
      ;;
    -*)
      die "unknown option: $1 (run with --help)"
      ;;
    *)
      break
      ;;
  esac
done

[ "$#" -eq 3 ] || {
  usage >&2
  exit 2
}

cli_arg="$1"
gui_arg="$2"
out_arg="$3"

IFS=',' read -r -a format_list <<< "$formats"
[ "${#format_list[@]}" -gt 0 ] || die "no package formats selected"
for fmt in "${format_list[@]}"; do
  case "$fmt" in
    appimage|deb|rpm) ;;
    *) die "unknown package format: $fmt (expected appimage, deb, or rpm)" ;;
  esac
done

has_format() {
  local wanted="$1"
  local fmt
  for fmt in "${format_list[@]}"; do
    [ "$fmt" = "$wanted" ] && return 0
  done
  return 1
}

need_tool() {
  local cmd="$1"
  local reason="$2"
  command -v "$cmd" >/dev/null 2>&1 || die "missing required tool: $cmd ($reason)"
}

# Common tools needed regardless of the selected formats.
need_tool realpath "path resolution"
need_tool objdump "ELF glibc version inspection"
need_tool head "ELF magic inspection"
need_tool od "ELF magic inspection"
need_tool install "staging package files"
need_tool mktemp "temporary build directory"
if has_format appimage; then
  need_tool curl "downloading pinned AppImage runtime"
  need_tool sha256sum "verifying AppImage runtime checksum"
  need_tool mksquashfs "building AppImage squashfs image"
fi
if has_format deb; then
  need_tool dpkg-deb "building .deb package"
fi
if has_format rpm; then
  need_tool rpmbuild "building .rpm package"
  need_tool rpm "verifying .rpm package"
fi

repo_root=$(realpath "$(dirname "$0")/..")
[ -f "$cli_arg" ] && [ -x "$cli_arg" ] || die "CLI executable not found or not executable: $cli_arg"
[ -f "$gui_arg" ] && [ -x "$gui_arg" ] || die "GUI executable not found or not executable: $gui_arg"
cli_bin=$(realpath "$cli_arg")
gui_bin=$(realpath "$gui_arg")

default_ver=$(sed -nE 's/^[[:space:]]*version:[[:space:]]*"([^"]+)".*/\1/p' "$repo_root/package.blood" | head -n 1)
[ -n "$default_ver" ] || die "could not determine version from $repo_root/package.blood"
version="${TRANSFUSE_VERSION:-$default_ver}"
version="${version#v}"
[ -n "$version" ] || die "empty package version"
# Tilde sorts prereleases before stable, and neither deb nor rpm allows '-' in
# the upstream version: 0.1.5-dev.1 becomes 0.1.5~dev.1.
pkg_version=${version/-/\~}
pkg_version=${pkg_version//-/.}

machine=$(uname -m)
case "$machine" in
  x86_64)
    arch=x64
    deb_arch=amd64
    runtime_arch=x86_64
    runtime_sha=2fca8b443c92510f1483a883f60061ad09b46b978b2631c807cd873a47ec260d
    ;;
  *)
    die "unsupported architecture: $machine"
    ;;
esac

check_binary() {
  local path="$1"
  local name="$2"
  local expected="$3"
  local magic actual
  magic=$(head -c 4 "$path" | od -An -tx1 | tr -d ' \n')
  [ "$magic" = "7f454c46" ] || die "$path is not an ELF binary"
  if ! actual=$("$path" --version); then
    die "$path --version failed"
  fi
  if [ "$actual" != "$expected" ]; then
    die "version mismatch for $name: got '$actual', expected '$expected'"
  fi
}

expected_cli="transfuse $version (linux-x86_64)"
expected_gui="transfuse-gui $version (linux-x86_64)"
check_binary "$cli_bin" "transfuse" "$expected_cli"
check_binary "$gui_bin" "transfuse-gui" "$expected_gui"

# Use the versions the binaries actually import. The build host may have a newer libc.
glibc_for() {
  local bin="$1"
  local found
  found=$(objdump -T "$bin" | sed -nE 's/.*\*UND\*.*\(GLIBC_([0-9.]+)\).*/\1/p' | sort -uV | tail -n 1)
  [[ "$found" =~ ^[0-9]+(\.[0-9]+)+$ ]] || die "no versioned glibc imports in $bin"
  printf '%s' "$found"
}
glibc_min=$(printf '%s\n%s\n' "$(glibc_for "$cli_bin")" "$(glibc_for "$gui_bin")" | sort -uV | tail -n 1)

[ -f "$repo_root/assets/icon.svg" ] || die "missing icon $repo_root/assets/icon.svg"
icon_png_src="$repo_root/assets/icon-1024.png"
[ -f "$icon_png_src" ] || icon_png_src=""

mkdir -p "$out_arg"
out=$(realpath "$out_arg")
stem="$out/transfuse-$version-linux-$arch"
work=$(mktemp -d "$out/.package.XXXXXXXX")
trap 'rm -rf "$work"' EXIT

root="$work/root"
desktop="share/applications/transfuse.desktop"
icon_svg="share/icons/hicolor/scalable/apps/transfuse.svg"
icon_png="share/icons/hicolor/1024x1024/apps/transfuse.png"
icon_512_2x="share/icons/hicolor/512x512@2/apps/transfuse.png"
copyright="share/doc/transfuse/copyright"
licenses="share/doc/transfuse/licenses"

install -Dm755 "$cli_bin" "$root/usr/bin/transfuse"
install -Dm755 "$gui_bin" "$root/usr/bin/transfuse-gui"
install -Dm644 "$repo_root/assets/icon.svg" "$root/usr/$icon_svg"
if [ -n "$icon_png_src" ]; then
  # hicolor-icon-theme's index.theme lists 512x512 and 512x512@2 (not 1024x1024);
  # keep 1024x1024 as well for compatibility with existing package checks.
  install -Dm644 "$icon_png_src" "$root/usr/$icon_png"
  install -Dm644 "$icon_png_src" "$root/usr/$icon_512_2x"
fi
if [ -f "$repo_root/LICENSE" ]; then
  install -Dm644 "$repo_root/LICENSE" "$root/usr/$copyright"
fi
install -Dm644 -t "$root/usr/$licenses" "$repo_root"/licenses/*

mkdir -p "$root/usr/share/applications"
cat > "$root/usr/$desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Transfuse
Comment=Cross-machine sync for AI coding agent skills and AGENTS.md
Exec=transfuse-gui
Icon=transfuse
Terminal=false
Categories=Development;Utility;
StartupWMClass=transfuse
EOF
chmod 0644 "$root/usr/$desktop"

build_appimage() {
  curl --fail --location --silent --show-error --retry 3 \
    "https://github.com/AppImage/type2-runtime/releases/download/20251108/runtime-$runtime_arch" \
    -o "$work/runtime"
  echo "$runtime_sha  $work/runtime" | sha256sum --check --status || die "AppImage runtime checksum mismatch"

  mkdir -p "$work/AppDir"
  cp -al "$root/usr" "$work/AppDir/"
  cat > "$work/AppDir/AppRun" <<'EOF'
#!/bin/sh
set -eu
here=${APPDIR:-$(CDPATH= cd -- "$(dirname -- "$0")" && pwd)}
is_cli=0
case "$(basename -- "$0")" in
  transfuse|transfuse-cli) is_cli=1 ;;
esac
if [ -n "${APPIMAGE:-}" ]; then
  case "$(basename -- "$APPIMAGE")" in
    transfuse|transfuse-cli) is_cli=1 ;;
  esac
fi
n=$#
while [ "$n" -gt 0 ]; do
  arg=$1
  shift
  if [ "$arg" = "--cli" ]; then
    is_cli=1
  else
    set -- "$@" "$arg"
  fi
  n=$((n - 1))
done
if [ "$is_cli" = "1" ]; then
  exec "$here/usr/bin/transfuse" "$@"
fi
exec "$here/usr/bin/transfuse-gui" "$@"
EOF
  chmod 0755 "$work/AppDir/AppRun"

  local icon_link="$icon_svg"
  [ -n "$icon_png_src" ] && icon_link="$icon_png"
  ln -s "usr/$icon_link" "$work/AppDir/.DirIcon"
  ln -s "usr/$icon_link" "$work/AppDir/transfuse.png"
  ln -s "usr/$desktop" "$work/AppDir/transfuse.desktop"

  mksquashfs "$work/AppDir" "$work/app.squashfs" -root-owned -noappend -comp gzip -no-progress >/dev/null
  cat "$work/runtime" "$work/app.squashfs" > "$stem.AppImage"
  chmod 0755 "$stem.AppImage"

  local appimage_ver appimage_cli_ver
  appimage_ver=$(cd "$work" && "$stem.AppImage" --appimage-extract-and-run --version)
  if [ "$appimage_ver" != "$expected_gui" ]; then
    die "AppImage GUI version mismatch: got '$appimage_ver', expected '$expected_gui'"
  fi
  appimage_cli_ver=$(cd "$work" && "$stem.AppImage" --appimage-extract-and-run --cli --version)
  if [ "$appimage_cli_ver" != "$expected_cli" ]; then
    die "AppImage CLI version mismatch: got '$appimage_cli_ver', expected '$expected_cli'"
  fi
  built+=("$stem.AppImage")
}

build_deb() {
  mkdir -p "$root/DEBIAN"
  cat > "$root/DEBIAN/control" <<EOF
Package: transfuse
Version: $pkg_version
Architecture: $deb_arch
Section: utils
Priority: optional
Maintainer: Transfuse Maintainers <support@dstyv.lol>
Homepage: https://transfuse.dstyv.lol
Depends: libc6 (>= $glibc_min), libgcc-s1, libwayland-client0, libxkbcommon0, libxcb1, libvulkan1, libfontconfig1, libharfbuzz0b, libfreetype6
Recommends: mesa-vulkan-drivers, xdg-utils
Description: Cross-machine sync for AI coding agent skills and AGENTS.md
 Transfuse syncs AI coding agent skills and AGENTS.md files across machines.
EOF
  cat > "$root/DEBIAN/postinst" <<'EOF'
#!/bin/sh
set -e
if [ "${1:-}" = "configure" ]; then
  if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
  fi
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
  fi
fi
EOF
  cat > "$root/DEBIAN/postrm" <<'EOF'
#!/bin/sh
set -e
if [ "${1:-}" = "remove" ] || [ "${1:-}" = "purge" ]; then
  if command -v gtk-update-icon-cache >/dev/null 2>&1; then
    gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
  fi
  if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database -q /usr/share/applications || true
  fi
fi
EOF
  chmod 0755 "$root/DEBIAN/postinst" "$root/DEBIAN/postrm"
  dpkg-deb --root-owner-group --build "$root" "$stem.deb"

  local installed="$work/installed-deb"
  mkdir -p "$installed"
  dpkg-deb --extract "$stem.deb" "$installed"
  local cli_ver gui_ver
  cli_ver=$("$installed/usr/bin/transfuse" --version)
  [ "$cli_ver" = "$expected_cli" ] || die "deb CLI binary version mismatch: got '$cli_ver', expected '$expected_cli'"
  gui_ver=$("$installed/usr/bin/transfuse-gui" --version)
  [ "$gui_ver" = "$expected_gui" ] || die "deb GUI binary version mismatch: got '$gui_ver', expected '$expected_gui'"
  grep -Fxq "StartupWMClass=transfuse" "$installed/usr/$desktop" || die "deb desktop entry missing StartupWMClass=transfuse"
  if [ -f "$root/usr/$copyright" ]; then
    cmp "$root/usr/$copyright" "$installed/usr/$copyright" || die "deb copyright file mismatch"
  fi
  diff -r "$repo_root/licenses" "$installed/usr/$licenses" || die "deb third-party license files mismatch"
  built+=("$stem.deb")
}

build_rpm() {
  local license_files=""
  if [ -f "$root/usr/$copyright" ]; then
    license_files="%license /usr/$copyright"
  fi
  local png_files=""
  if [ -n "$icon_png_src" ]; then
    png_files="/usr/$icon_png
/usr/$icon_512_2x"
  fi

  mkdir -p "$work/rpm"
  cat > "$work/transfuse.spec" <<EOF
Name: transfuse
Version: $pkg_version
Release: 1
Summary: Cross-machine sync for AI coding agent skills and AGENTS.md
License: MIT
URL: https://transfuse.dstyv.lol
AutoReqProv: no
Requires: glibc >= $glibc_min, libgcc_s.so.1()(64bit)
Requires: libwayland-client.so.0()(64bit), libxkbcommon.so.0()(64bit), libxcb.so.1()(64bit), libvulkan.so.1()(64bit), libharfbuzz.so.0()(64bit), libfontconfig.so.1()(64bit), libfreetype.so.6()(64bit)
Recommends: mesa-vulkan-drivers, xdg-utils

%description
Transfuse syncs AI coding agent skills and AGENTS.md files across machines.

%install
mkdir -p "%{buildroot}"
cp -a "$root/usr" "%{buildroot}/"

%files
/usr/bin/transfuse
/usr/bin/transfuse-gui
/usr/$icon_svg
$png_files
/usr/$desktop
%dir /usr/share/doc/transfuse
%license /usr/$licenses
$license_files

%post
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi

%postun
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -t -f /usr/share/icons/hicolor || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database -q /usr/share/applications || true
fi
EOF
  rpmbuild -bb --define "_topdir $work/rpm" --define 'debug_package %{nil}' --define '__strip /bin/true' "$work/transfuse.spec"
  cp "$work/rpm/RPMS/$machine/"*.rpm "$stem.rpm"

  local rpm_files
  rpm_files=$(rpm -qp --list "$stem.rpm")
  for f in /usr/bin/transfuse /usr/bin/transfuse-gui "/usr/$desktop" "/usr/$icon_svg"; do
    grep -Fxq "$f" <<< "$rpm_files" || die "rpm missing file: $f"
  done
  if [ -n "$icon_png_src" ]; then
    grep -Fxq "/usr/$icon_png" <<< "$rpm_files" || die "rpm missing file: /usr/$icon_png"
    grep -Fxq "/usr/$icon_512_2x" <<< "$rpm_files" || die "rpm missing file: /usr/$icon_512_2x"
  fi
  [ "$(rpm -qp --queryformat '%{LICENSE}' "$stem.rpm")" = "MIT" ] || die "rpm LICENSE metadata mismatch"
  if [ -f "$root/usr/$copyright" ]; then
    local rpm_licenses
    rpm_licenses=$(rpm -qp --list --licensefiles "$stem.rpm")
    grep -Fxq "/usr/$copyright" <<< "$rpm_licenses" || die "rpm missing license file: /usr/$copyright"
  fi
  local license marked
  marked=$(rpm -qp --licensefiles "$stem.rpm")
  for license in "$repo_root"/licenses/*; do
    grep -Fxq "/usr/$licenses/$(basename "$license")" <<< "$marked" || die "rpm missing license file: $license"
  done
  built+=("$stem.rpm")
}

built=()
for fmt in "${format_list[@]}"; do
  case "$fmt" in
    appimage) build_appimage ;;
    deb) build_deb ;;
    rpm) build_rpm ;;
  esac
done

ls -lh "${built[@]}"
