#!/bin/sh
# Install transfuse (CLI + optional desktop GUI) from https://transfuse-releases.dstyv.lol
# Usage:
#   curl -fsSL https://transfuse-releases.dstyv.lol/install.sh | sh
#   curl -fsSL https://transfuse-releases.dstyv.lol/install.sh | sh -s -- --gui
set -eu

BASE_URL="${TRANSFUSE_UPDATE_URL:-https://transfuse-releases.dstyv.lol}"
INSTALL_DIR="${TRANSFUSE_INSTALL_DIR:-$HOME/.local/bin}"
APP_DIR="${TRANSFUSE_APP_DIR:-$HOME/Applications}"
VERSION="${TRANSFUSE_VERSION:-}"
GUI_MODE=""
NO_MODIFY_PATH="${TRANSFUSE_NO_MODIFY_PATH:-0}"
NO_DESKTOP="${TRANSFUSE_NO_DESKTOP:-0}"
NO_DAEMON="${TRANSFUSE_NO_DAEMON:-0}"

if [ "${TRANSFUSE_CLI_ONLY:-0}" = "1" ]; then
    GUI_MODE="cli"
elif [ "${TRANSFUSE_GUI:-0}" = "1" ]; then
    GUI_MODE="gui"
fi

ICON_SVG_SHA256="35a873180d432d6de782712fc6210c873d7caa2835830d324dd37bc62d9848d7"
ICON_ICNS_SHA256="03b5d95a8a80872c452be0ca570175ab738f7aca27f8036b9cd9d2e07edf644c"

usage() {
    cat <<'EOF'
Install transfuse from the signed release feed.

Usage:
  install.sh [options]

Options:
  --version <X.Y.Z>   Install a specific release version instead of latest stable
  --dir <path>        CLI install directory (default: ~/.local/bin)
  --app-dir <path>    macOS .app bundle directory (default: ~/Applications)
  --base-url <url>    Release feed base URL (default: https://transfuse-releases.dstyv.lol)
  --gui               Also install transfuse-gui and desktop integration
  --cli-only          Install only the headless transfuse CLI/daemon/TUI binary
  --no-desktop        Skip macOS .app bundle / Linux .desktop launcher creation
  --no-daemon         Skip automatic background daemon registration and startup
  --no-modify-path    Do not edit shell profile files to add the install directory
  -h, --help          Show this help message

Defaults:
  macOS:         installs CLI + GUI in ~/Applications/Transfuse.app (with ~/.local/bin/transfuse symlink)
  Linux desktop: installs CLI + GUI + .desktop launcher (when DISPLAY/WAYLAND_DISPLAY/XDG_CURRENT_DESKTOP is set)
  Linux server:  installs CLI only; pass --gui to also install transfuse-gui and a desktop launcher
EOF
}

die() {
    printf 'error: %s\n' "$*" >&2
    exit 1
}

need_cmd() {
    command -v "$1" >/dev/null 2>&1 || die "required command not found: $1"
}

while [ "$#" -gt 0 ]; do
    case "$1" in
        --version)
            [ "$#" -ge 2 ] || die "--version requires an argument"
            VERSION="$2"
            shift 2
            ;;
        --version=*)
            VERSION="${1#--version=}"
            shift
            ;;
        --dir)
            [ "$#" -ge 2 ] || die "--dir requires an argument"
            INSTALL_DIR="$2"
            shift 2
            ;;
        --dir=*)
            INSTALL_DIR="${1#--dir=}"
            shift
            ;;
        --app-dir)
            [ "$#" -ge 2 ] || die "--app-dir requires an argument"
            APP_DIR="$2"
            shift 2
            ;;
        --app-dir=*)
            APP_DIR="${1#--app-dir=}"
            shift
            ;;
        --base-url)
            [ "$#" -ge 2 ] || die "--base-url requires an argument"
            BASE_URL="$2"
            shift 2
            ;;
        --base-url=*)
            BASE_URL="${1#--base-url=}"
            shift
            ;;
        --gui)
            GUI_MODE="gui"
            shift
            ;;
        --cli-only)
            GUI_MODE="cli"
            shift
            ;;
        --no-desktop)
            NO_DESKTOP=1
            shift
            ;;
        --no-daemon)
            NO_DAEMON=1
            shift
            ;;
        --no-modify-path)
            NO_MODIFY_PATH=1
            shift
            ;;
        -h|--help)
            usage
            exit 0
            ;;
        *)
            die "unknown option: $1 (run with --help)"
            ;;
    esac
done

BASE_URL="${BASE_URL%/}"
VERSION="${VERSION#v}"

detect_target() {
    os="$(uname -s)"
    arch="$(uname -m)"
    case "$os:$arch" in
        Darwin:arm64|Darwin:aarch64)
            printf '%s' "macos-arm64"
            ;;
        Linux:x86_64|Linux:amd64)
            printf '%s' "linux-x86_64"
            ;;
        *)
            die "unsupported platform: $os/$arch (prebuilt releases support macos-arm64, linux-x86_64, windows-x86_64; build from source with Blood 0.0.29)"
            ;;
    esac
}

download() {
    url="$1"
    out="$2"
    if command -v curl >/dev/null 2>&1; then
        curl -fsSL --retry 3 "$url" -o "$out"
    elif command -v wget >/dev/null 2>&1; then
        wget -qO "$out" "$url"
    else
        die "curl or wget is required to download release archives"
    fi
}

sha256_file() {
    file="$1"
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$file" | awk '{print $1}'
    elif command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$file" | awk '{print $1}'
    elif command -v openssl >/dev/null 2>&1; then
        openssl dgst -sha256 "$file" | awk '{print $NF}'
    else
        die "sha256sum, shasum, or openssl is required to verify downloads"
    fi
}

# Parse version, cli path/sha256, and optional gui path/sha256 from release manifest JSON.
# Outputs 5 lines: version, cli_path, cli_sha256, gui_path, gui_sha256
parse_manifest() {
    manifest_file="$1"
    target="$2"
    if command -v python3 >/dev/null 2>&1; then
        python3 - "$manifest_file" "$target" <<'PY'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as fh:
    data = json.load(fh)
ver = data.get("version", "")
entry = data.get("targets", {}).get(sys.argv[2])
if not entry or "cli" not in entry:
    sys.exit(2)
cli = entry["cli"]
gui = entry.get("gui") or {}
print(ver)
print(cli.get("path", ""))
print(cli.get("sha256", ""))
print(gui.get("path", ""))
print(gui.get("sha256", ""))
PY
    elif command -v jq >/dev/null 2>&1; then
        jq -er --arg t "$target" '
            .targets[$t].cli as $c |
            (.targets[$t].gui // {}) as $g |
            .version, $c.path, $c.sha256, ($g.path // ""), ($g.sha256 // "")
        ' "$manifest_file"
    else
        # Pure POSIX awk fallback for scripts/release.py pretty-printed JSON
        awk -v target="$target" '
            function strval(line,   s) {
                s = line
                sub(/^[^:]*:[[:space:]]*"/, "", s)
                sub(/"[[:space:]]*,?[[:space:]]*$/, "", s)
                return s
            }
            {
                if ($0 ~ /^[[:space:]]*"version"[[:space:]]*:/) {
                    ver = strval($0)
                }
                if ($0 ~ /^[[:space:]]*"targets"[[:space:]]*:[[:space:]]*\{/) {
                    in_targets = 1
                    next
                }
                if (in_targets && !in_target && index($0, "\"" target "\"") > 0 && $0 ~ /\{[[:space:]]*$/) {
                    in_target = 1
                    depth = 1
                    next
                }
                if (in_target) {
                    if ($0 ~ /^[[:space:]]*"cli"[[:space:]]*:[[:space:]]*\{/) {
                        section = "cli"
                        depth++
                        next
                    }
                    if ($0 ~ /^[[:space:]]*"gui"[[:space:]]*:[[:space:]]*\{/) {
                        section = "gui"
                        depth++
                        next
                    }
                    if (section == "cli" && $0 ~ /"path"[[:space:]]*:/) cli_path = strval($0)
                    if (section == "cli" && $0 ~ /"sha256"[[:space:]]*:/) cli_sha = strval($0)
                    if (section == "gui" && $0 ~ /"path"[[:space:]]*:/) gui_path = strval($0)
                    if (section == "gui" && $0 ~ /"sha256"[[:space:]]*:/) gui_sha = strval($0)
                    if ($0 ~ /\}/) {
                        depth--
                        if (depth == 1) section = ""
                        if (depth <= 0) in_target = 0
                    }
                }
            }
            END {
                if (ver == "" || cli_path == "" || cli_sha == "") exit 2
                print ver
                print cli_path
                print cli_sha
                print gui_path
                print gui_sha
            }
        ' "$manifest_file"
    fi
}

install_archive() {
    rel_path="$1"
    expected_sha="$2"
    bin_name="$3"
    dest_dir="$4"
    archive_file="$TMPDIR_WORK/${bin_name}.tar.gz"
    extract_dir="$TMPDIR_WORK/extract-${bin_name}"

    printf 'Downloading %s...\n' "$bin_name"
    download "$BASE_URL/$rel_path" "$archive_file"

    actual_sha="$(sha256_file "$archive_file")"
    if [ "$actual_sha" != "$expected_sha" ]; then
        die "SHA-256 mismatch for $bin_name (expected $expected_sha, got $actual_sha)"
    fi

    mkdir -p "$extract_dir" "$dest_dir"
    tar -xzf "$archive_file" -C "$extract_dir"
    [ -f "$extract_dir/$bin_name" ] || die "archive did not contain expected binary: $bin_name"
    chmod 0755 "$extract_dir/$bin_name"

    tmp_dest="$dest_dir/.${bin_name}.new.$$"
    cp "$extract_dir/$bin_name" "$tmp_dest"
    chmod 0755 "$tmp_dest"
    mv -f "$tmp_dest" "$dest_dir/$bin_name"

    if [ "$(uname -s)" = "Darwin" ] && command -v xattr >/dev/null 2>&1; then
        xattr -dr com.apple.quarantine "$dest_dir/$bin_name" 2>/dev/null || true
    fi
}

download_verified_asset() {
    rel_path="$1"
    expected_sha="$2"
    dest_path="$3"
    tmp_asset="$TMPDIR_WORK/$(basename "$dest_path")"
    if ! download "$BASE_URL/$rel_path" "$tmp_asset" 2>/dev/null; then
        printf 'warning: could not fetch %s/%s; skipping icon install.\n' "$BASE_URL" "$rel_path" >&2
        return 1
    fi
    actual_sha="$(sha256_file "$tmp_asset")"
    if [ "$actual_sha" != "$expected_sha" ]; then
        die "SHA-256 mismatch for $rel_path (expected $expected_sha, got $actual_sha)"
    fi
    mkdir -p "$(dirname "$dest_path")"
    cp "$tmp_asset" "${dest_path}.new.$$"
    mv -f "${dest_path}.new.$$" "$dest_path"
}

install_macos_bundle() {
    bundle="$APP_DIR/Transfuse.app"
    contents="$bundle/Contents"
    macos_dir="$contents/MacOS"
    res_dir="$contents/Resources"

    mkdir -p "$macos_dir" "$res_dir" "$INSTALL_DIR"
    install_archive "$CLI_PATH" "$CLI_SHA" "transfuse" "$macos_dir"
    install_archive "$GUI_PATH" "$GUI_SHA" "transfuse-gui" "$macos_dir"
    download_verified_asset "assets/Transfuse.icns" "$ICON_ICNS_SHA256" "$res_dir/Transfuse.icns" || true

    cat > "$contents/Info.plist.new.$$" <<EOF
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>CFBundleDevelopmentRegion</key>
  <string>en</string>
  <key>CFBundleDisplayName</key>
  <string>Transfuse</string>
  <key>CFBundleExecutable</key>
  <string>transfuse-gui</string>
  <key>CFBundleIconFile</key>
  <string>Transfuse</string>
  <key>CFBundleIdentifier</key>
  <string>dev.transfuse.app</string>
  <key>CFBundleInfoDictionaryVersion</key>
  <string>6.0</string>
  <key>CFBundleName</key>
  <string>Transfuse</string>
  <key>CFBundlePackageType</key>
  <string>APPL</string>
  <key>CFBundleShortVersionString</key>
  <string>$RESOLVED_VERSION</string>
  <key>CFBundleVersion</key>
  <string>$RESOLVED_VERSION</string>
  <key>LSApplicationCategoryType</key>
  <string>public.app-category.developer-tools</string>
  <key>LSMinimumSystemVersion</key>
  <string>14.4</string>
  <key>NSHighResolutionCapable</key>
  <true/>
  <key>NSSupportsAutomaticGraphicsSwitching</key>
  <true/>
</dict>
</plist>
EOF
    mv -f "$contents/Info.plist.new.$$" "$contents/Info.plist"

    # Replace any older flat CLI/GUI copy in $INSTALL_DIR with a symlink to the bundle CLI
    ln -sfn "$macos_dir/transfuse" "$INSTALL_DIR/transfuse"
    if [ -e "$INSTALL_DIR/transfuse-gui" ] || [ -L "$INSTALL_DIR/transfuse-gui" ]; then
        rm -f "$INSTALL_DIR/transfuse-gui"
    fi

    if command -v xattr >/dev/null 2>&1; then
        xattr -dr com.apple.quarantine "$bundle" 2>/dev/null || true
    fi
    touch "$bundle" 2>/dev/null || true
    lsreg="/System/Library/Frameworks/CoreServices.framework/Frameworks/LaunchServices.framework/Support/lsregister"
    if [ -x "$lsreg" ]; then
        "$lsreg" -f "$bundle" >/dev/null 2>&1 || true
    fi
}

install_linux_desktop() {
    xdg_data="${XDG_DATA_HOME:-$HOME/.local/share}"
    icon_dir="$xdg_data/icons/hicolor"
    icon_dest="$icon_dir/scalable/apps/transfuse.svg"
    app_dest="$xdg_data/applications/transfuse.desktop"

    download_verified_asset "assets/icon.svg" "$ICON_SVG_SHA256" "$icon_dest" || true
    mkdir -p "$xdg_data/applications"
    cat > "$app_dest.new.$$" <<EOF
[Desktop Entry]
Type=Application
Name=Transfuse
Comment=Cross-machine sync for AI coding agent skills and AGENTS.md
Exec="$INSTALL_DIR/transfuse-gui"
Icon=transfuse
Terminal=false
Categories=Development;Utility;
StartupWMClass=transfuse
EOF
    mv -f "$app_dest.new.$$" "$app_dest"

    if command -v gtk-update-icon-cache >/dev/null 2>&1; then
        gtk-update-icon-cache -q -t -f "$icon_dir" 2>/dev/null || true
    else
        touch "$icon_dir" 2>/dev/null || true
    fi
    if command -v update-desktop-database >/dev/null 2>&1; then
        update-desktop-database "$xdg_data/applications" 2>/dev/null || true
    fi
}

ensure_path() {
    case ":$PATH:" in
        *":$INSTALL_DIR:"*)
            return 0
            ;;
    esac

    if [ "$NO_MODIFY_PATH" = "1" ]; then
        printf '\nAdd %s to your PATH:\n  export PATH="%s:$PATH"\n' "$INSTALL_DIR" "$INSTALL_DIR"
        return 0
    fi

    shell_name="$(basename "${SHELL:-sh}")"
    case "$shell_name" in
        zsh)
            rc_file="$HOME/.zshrc"
            line="export PATH=\"$INSTALL_DIR:\$PATH\""
            ;;
        bash)
            if [ -f "$HOME/.bashrc" ] || [ "$(uname -s)" != "Darwin" ]; then
                rc_file="$HOME/.bashrc"
            else
                rc_file="$HOME/.bash_profile"
            fi
            line="export PATH=\"$INSTALL_DIR:\$PATH\""
            ;;
        fish)
            rc_file="$HOME/.config/fish/config.fish"
            line="fish_add_path \"$INSTALL_DIR\""
            ;;
        *)
            rc_file="$HOME/.profile"
            line="export PATH=\"$INSTALL_DIR:\$PATH\""
            ;;
    esac

    mkdir -p "$(dirname "$rc_file")"
    if [ -f "$rc_file" ] && grep -F "$INSTALL_DIR" "$rc_file" >/dev/null 2>&1; then
        printf '\n%s is already referenced in %s (restart your shell if needed).\n' "$INSTALL_DIR" "$rc_file"
    else
        printf '\n# transfuse\n%s\n' "$line" >> "$rc_file"
        printf '\nAdded %s to PATH in %s.\nRestart your shell or run:\n  %s\n' "$INSTALL_DIR" "$rc_file" "$line"
    fi
}

need_cmd tar
need_cmd awk

TARGET="$(detect_target)"
if [ -z "$GUI_MODE" ]; then
    if [ "$TARGET" = "macos-arm64" ] || [ -n "${DISPLAY:-}" ] || [ -n "${WAYLAND_DISPLAY:-}" ] || [ -n "${XDG_CURRENT_DESKTOP:-}" ]; then
        GUI_MODE="gui"
    else
        GUI_MODE="cli"
    fi
fi

TMPDIR_WORK="$(mktemp -d "${TMPDIR:-/tmp}/transfuse-install.XXXXXX")"
trap 'rm -rf "$TMPDIR_WORK"' EXIT INT TERM

if [ -n "$VERSION" ]; then
    MANIFEST_URL="$BASE_URL/releases/v$VERSION/manifest.json"
else
    MANIFEST_URL="$BASE_URL/stable.json"
fi

MANIFEST_FILE="$TMPDIR_WORK/manifest.json"
printf 'Fetching release manifest from %s...\n' "$MANIFEST_URL"
download "$MANIFEST_URL" "$MANIFEST_FILE"

PARSED="$(parse_manifest "$MANIFEST_FILE" "$TARGET")" || die "target $TARGET not found in release manifest"
RESOLVED_VERSION="$(printf '%s\n' "$PARSED" | sed -n '1p')"
CLI_PATH="$(printf '%s\n' "$PARSED" | sed -n '2p')"
CLI_SHA="$(printf '%s\n' "$PARSED" | sed -n '3p')"
GUI_PATH="$(printf '%s\n' "$PARSED" | sed -n '4p')"
GUI_SHA="$(printf '%s\n' "$PARSED" | sed -n '5p')"

[ -n "$CLI_PATH" ] && [ -n "$CLI_SHA" ] || die "incomplete CLI entry in manifest for $TARGET"

WANT_GUI=0
if [ "$GUI_MODE" = "gui" ] && [ -n "$GUI_PATH" ] && [ -n "$GUI_SHA" ]; then
    WANT_GUI=1
fi

INSTALLED_BUNDLE=0
INSTALLED_DESKTOP=0
if [ "$TARGET" = "macos-arm64" ] && [ "$WANT_GUI" = "1" ] && [ "$NO_DESKTOP" != "1" ]; then
    install_macos_bundle
    INSTALLED_BUNDLE=1
else
    install_archive "$CLI_PATH" "$CLI_SHA" "transfuse" "$INSTALL_DIR"
    if [ "$WANT_GUI" = "1" ]; then
        install_archive "$GUI_PATH" "$GUI_SHA" "transfuse-gui" "$INSTALL_DIR"
        if [ "$TARGET" = "linux-x86_64" ] && [ "$NO_DESKTOP" != "1" ]; then
            install_linux_desktop
            INSTALLED_DESKTOP=1
        fi
    fi
fi

DAEMON_INSTALLED=0
if [ "$NO_DAEMON" != "1" ]; then
    if [ "$INSTALLED_BUNDLE" = "1" ]; then
        DAEMON_CLI="$APP_DIR/Transfuse.app/Contents/MacOS/transfuse"
    else
        DAEMON_CLI="$INSTALL_DIR/transfuse"
    fi
    if PATH="$INSTALL_DIR:$PATH" "$DAEMON_CLI" daemon install >/dev/null 2>&1; then
        DAEMON_INSTALLED=1
    fi
fi

printf '\nInstalled transfuse v%s (%s)\n' "$RESOLVED_VERSION" "$TARGET"
if [ "$INSTALLED_BUNDLE" = "1" ]; then
    printf '  - %s/Transfuse.app\n  - %s/transfuse -> %s/Transfuse.app/Contents/MacOS/transfuse\n' "$APP_DIR" "$INSTALL_DIR" "$APP_DIR"
elif [ "$WANT_GUI" = "1" ]; then
    printf '  - %s/transfuse\n  - %s/transfuse-gui\n' "$INSTALL_DIR" "$INSTALL_DIR"
    if [ "$INSTALLED_DESKTOP" = "1" ]; then
        printf '  - %s/applications/transfuse.desktop\n' "${XDG_DATA_HOME:-$HOME/.local/share}"
    fi
else
    printf '  - %s/transfuse\n' "$INSTALL_DIR"
    if [ "$TARGET" = "linux-x86_64" ] && [ -n "$GUI_PATH" ]; then
        printf 'Tip: pass --gui to also install transfuse-gui and a desktop launcher.\n'
    fi
fi
if [ "$DAEMON_INSTALLED" = "1" ]; then
    printf '  - Sync daemon installed and started\n'
elif [ "$NO_DAEMON" != "1" ]; then
    printf 'Note: could not register the background daemon automatically (run `transfuse daemon install` manually if needed).\n'
fi

ensure_path

printf '\nNext steps:\n'
if [ "$WANT_GUI" = "1" ]; then
    printf '  Launch Transfuse, or run: transfuse login https://transfuse.dstyv.lol\n'
else
    printf '  transfuse login https://transfuse.dstyv.lol\n'
fi
if [ "$DAEMON_INSTALLED" != "1" ] && [ "$NO_DAEMON" != "1" ]; then
    printf '  transfuse daemon install\n'
fi
