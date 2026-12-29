#!/usr/bin/env bash
# Render every GUI scene in every theme and build a self-contained HTML contact sheet.
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: scripts/snap-all.sh [options] [out_dir]

Render every GUI scene in every theme in parallel and generate a dark-mode
3-column HTML contact sheet at <out_dir>/index.html.

Options:
  --bin <path>      GUI binary (default: ./gui/transfuse-gui, else ./transfuse-gui)
  --themes <list>   Comma-separated themes: dark,light (default: dark,light)
  --width <pt>      Viewport width in points (default: 1120)
  --height <pt>     Viewport height in points (default: 720)
  --scale <1|2>     Backing scale (default: 2)
  --jobs <n>        Parallel render jobs (default: 6)
  -h, --help        Show this help

Positional:
  out_dir           Output directory (default: snapshots)
EOF
}

die() {
  echo "error: $*" >&2
  exit 2
}

BIN=""
THEMES="dark,light"
WIDTH=1120
HEIGHT=720
SCALE=2
JOBS=6
OUT=""

while [ "$#" -gt 0 ]; do
  case "$1" in
    --bin)
      [ "$#" -ge 2 ] || die "--bin requires a value"
      BIN="$2"
      shift 2
      ;;
    --bin=*)
      BIN="${1#--bin=}"
      shift
      ;;
    --themes)
      [ "$#" -ge 2 ] || die "--themes requires a value"
      THEMES="$2"
      shift 2
      ;;
    --themes=*)
      THEMES="${1#--themes=}"
      shift
      ;;
    --width)
      [ "$#" -ge 2 ] || die "--width requires a value"
      WIDTH="$2"
      shift 2
      ;;
    --width=*)
      WIDTH="${1#--width=}"
      shift
      ;;
    --height)
      [ "$#" -ge 2 ] || die "--height requires a value"
      HEIGHT="$2"
      shift 2
      ;;
    --height=*)
      HEIGHT="${1#--height=}"
      shift
      ;;
    --scale)
      [ "$#" -ge 2 ] || die "--scale requires a value"
      SCALE="$2"
      shift 2
      ;;
    --scale=*)
      SCALE="${1#--scale=}"
      shift
      ;;
    --jobs)
      [ "$#" -ge 2 ] || die "--jobs requires a value"
      JOBS="$2"
      shift 2
      ;;
    --jobs=*)
      JOBS="${1#--jobs=}"
      shift
      ;;
    -h|--help)
      usage
      exit 0
      ;;
    --)
      shift
      while [ "$#" -gt 0 ]; do
        [ -z "$OUT" ] || die "unexpected extra argument: $1"
        OUT="$1"
        shift
      done
      ;;
    -*)
      echo "error: unknown option: $1" >&2
      usage >&2
      exit 2
      ;;
    *)
      [ -z "$OUT" ] || die "unexpected extra argument: $1"
      OUT="$1"
      shift
      ;;
  esac
done

[ -n "$OUT" ] || OUT="snapshots"

case "$WIDTH" in ''|*[!0-9]*) die "--width must be an integer (320..4096)";; esac
case "$HEIGHT" in ''|*[!0-9]*) die "--height must be an integer (320..4096)";; esac
case "$JOBS" in ''|*[!0-9]*|0) die "--jobs must be a positive integer";; esac
case "$SCALE" in 1|2) ;; *) die "--scale must be 1 or 2";; esac

command -v python3 >/dev/null 2>&1 || die "python3 is required to generate the contact sheet"

if [ -z "$BIN" ]; then
  if [ -x ./gui/transfuse-gui ]; then
    BIN=./gui/transfuse-gui
  elif [ -x ./transfuse-gui ]; then
    BIN=./transfuse-gui
  else
    die "no GUI binary found at ./gui/transfuse-gui or ./transfuse-gui; pass --bin <path>"
  fi
fi
[ -x "$BIN" ] || die "GUI binary not found or not executable: $BIN"

IFS=',' read -r -a RAW_THEMES <<< "$THEMES"
THEME_LIST=()
for raw in "${RAW_THEMES[@]}"; do
  theme="$(printf '%s' "$raw" | tr -d '[:space:]')"
  case "$theme" in
    dark|light)
      duplicate=0
      for existing in "${THEME_LIST[@]}"; do
        if [ "$existing" = "$theme" ]; then duplicate=1; fi
      done
      if [ "$duplicate" -eq 0 ]; then THEME_LIST+=("$theme"); fi
      ;;
    '') ;;
    *) die "unsupported theme '$theme' (expected dark or light)" ;;
  esac
done
[ "${#THEME_LIST[@]}" -gt 0 ] || die "--themes must list at least one of dark,light"

WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

SCENES_FILE="$WORK/scenes.txt"
if ! "$BIN" --list-scenes > "$SCENES_FILE"; then
  echo "error: failed to list scenes with '$BIN --list-scenes'" >&2
  exit 1
fi

SCENES=()
while IFS= read -r line || [ -n "$line" ]; do
  line="${line%$'\r'}"
  line="${line#"${line%%[![:space:]]*}"}"
  line="${line%"${line##*[![:space:]]}"}"
  if [ -n "$line" ]; then
    case "$line" in
      */*|.|..)
        echo "error: refusing unsafe scene name from binary: $line" >&2
        exit 1
        ;;
    esac
    SCENES+=("$line")
  fi
done < "$SCENES_FILE"
[ "${#SCENES[@]}" -gt 0 ] || {
  echo "error: '$BIN --list-scenes' returned no scenes" >&2
  exit 1
}

mkdir -p "$OUT/states"
FAIL_LOG="$WORK/failed"
: > "$FAIL_LOG"

render_one() {
  local scene="$1"
  local theme="$2"
  local out="$OUT/states/${scene}-${theme}.png"
  local log="$WORK/${scene}-${theme}.log"
  rm -f "$out"
  if ! "$BIN" --snap "$out" --scene "$scene" --theme "$theme" \
        --width "$WIDTH" --height "$HEIGHT" --scale "$SCALE" >"$log" 2>&1; then
    printf 'render failed: %s (%s)\n' "$scene" "$theme" >> "$FAIL_LOG"
    return 0
  fi
  if [ ! -s "$out" ]; then
    printf 'empty or missing output: %s (%s)\n' "$scene" "$theme" >> "$FAIL_LOG"
    return 0
  fi
  local magic
  magic="$(od -An -tx1 -N8 "$out" | tr -d ' \n')"
  if [ "$magic" != "89504e470d0a1a0a" ]; then
    printf 'non-PNG output: %s (%s)\n' "$scene" "$theme" >> "$FAIL_LOG"
    return 0
  fi
}

TASKS=()
for scene in "${SCENES[@]}"; do
  for theme in "${THEME_LIST[@]}"; do
    TASKS+=("$scene|$theme")
  done
done

echo "Rendering ${#SCENES[@]} scenes x ${#THEME_LIST[@]} themes (${#TASKS[@]} snapshots) with $JOBS job(s)..."

index=0
total="${#TASKS[@]}"
while [ "$index" -lt "$total" ]; do
  batch_end=$((index + JOBS))
  if [ "$batch_end" -gt "$total" ]; then batch_end="$total"; fi
  pids=()
  while [ "$index" -lt "$batch_end" ]; do
    task="${TASKS[$index]}"
    scene="${task%%|*}"
    theme="${task#*|}"
    render_one "$scene" "$theme" &
    pids+=("$!")
    index=$((index + 1))
  done
  for pid in "${pids[@]}"; do
    wait "$pid" || true
  done
done

if [ -s "$FAIL_LOG" ]; then
  echo "error: snapshot rendering failed:" >&2
  while IFS= read -r line; do
    echo "  $line" >&2
  done < "$FAIL_LOG"
  for log in "$WORK"/*.log; do
    [ -f "$log" ] || continue
    if [ -s "$log" ]; then
      echo "--- $(basename "$log") ---" >&2
      cat "$log" >&2
    fi
  done
  exit 1
fi

for task in "${TASKS[@]}"; do
  scene="${task%%|*}"
  theme="${task#*|}"
  out="$OUT/states/${scene}-${theme}.png"
  if [ ! -s "$out" ]; then
    echo "error: missing snapshot after render: $out" >&2
    exit 1
  fi
done

python3 - "$OUT" "$BIN" "$WIDTH" "$HEIGHT" "$SCALE" "$(IFS=,; printf '%s' "${THEME_LIST[*]}")" "${SCENES[@]}" <<'PY'
import html
import sys
from pathlib import Path
from urllib.parse import quote

out_dir = Path(sys.argv[1])
binary = sys.argv[2]
width = sys.argv[3]
height = sys.argv[4]
scale = sys.argv[5]
themes = [t for t in sys.argv[6].split(",") if t]
scenes = sys.argv[7:]

esc = html.escape

cards = []
for scene in scenes:
    for theme in themes:
        rel = f"states/{scene}-{theme}.png"
        href = quote(rel, safe="/-_.~")
        alt = f"{scene} ({theme})"
        cards.append(
            "    <a class=\"card\" href=\"{href}\" target=\"_blank\" rel=\"noopener\">\n"
            "      <span class=\"thumb\"><img src=\"{href}\" alt=\"{alt}\" loading=\"lazy\"></span>\n"
            "      <span class=\"label\"><strong>{scene}</strong>"
            "<span class=\"theme theme-{theme}\">{theme}</span></span>\n"
            "    </a>".format(
                href=esc(href, quote=True),
                alt=esc(alt, quote=True),
                scene=esc(scene),
                theme=esc(theme),
            )
        )

template = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITLE__</title>
<style>
:root { color-scheme: dark; }
* { box-sizing: border-box; }
body { margin: 0; background: #0b0d10; color: #e6e9ef; font: 14px/1.45 ui-sans-serif, system-ui, -apple-system, "Segoe UI", sans-serif; }
header { padding: 24px 28px 10px; }
h1 { margin: 0 0 4px; font-size: 20px; font-weight: 600; letter-spacing: -0.01em; }
.meta { color: #8b93a1; font-size: 12px; word-break: break-word; }
main { padding: 12px 28px 36px; }
.grid { display: grid; grid-template-columns: repeat(3, minmax(0, 1fr)); gap: 18px; }
@media (max-width: 1000px) { .grid { grid-template-columns: repeat(2, minmax(0, 1fr)); } }
@media (max-width: 640px) { .grid { grid-template-columns: 1fr; } }
.card { display: flex; flex-direction: column; background: #151920; border: 1px solid #242a35; border-radius: 10px; overflow: hidden; text-decoration: none; color: inherit; transition: border-color 0.12s ease, transform 0.12s ease; }
.card:hover, .card:focus-visible { border-color: #4c7dff; transform: translateY(-1px); outline: none; }
.thumb { display: block; aspect-ratio: __WIDTH__ / __HEIGHT__; background: #0e1116; }
.thumb img { display: block; width: 100%; height: 100%; object-fit: contain; }
.label { display: flex; align-items: center; justify-content: space-between; gap: 8px; padding: 9px 12px; font-size: 13px; }
.theme { padding: 1px 8px; border-radius: 999px; font-size: 11px; text-transform: uppercase; letter-spacing: 0.04em; }
.theme-dark { background: #1f2937; color: #cbd5e1; }
.theme-light { background: #e5e7eb; color: #1f2937; }
</style>
</head>
<body>
<header>
  <h1>Transfuse snapshots</h1>
  <div class="meta">__META__</div>
</header>
<main>
  <div class="grid">
__CARDS__
  </div>
</main>
</body>
</html>
"""

meta = "{} snapshots &middot; {} scenes &times; {} themes &middot; {} &middot; {}&times;{} @ {}x".format(
    len(cards), len(scenes), len(themes), esc(binary), esc(width), esc(height), esc(scale)
)
page = (
    template.replace("__TITLE__", "Transfuse snapshots")
    .replace("__WIDTH__", width)
    .replace("__HEIGHT__", height)
    .replace("__META__", meta)
    .replace("__CARDS__", "\n".join(cards))
)
(out_dir / "index.html").write_text(page, encoding="utf-8")
PY

echo "Wrote $OUT/index.html (${#TASKS[@]} snapshots)"
