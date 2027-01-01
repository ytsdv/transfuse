<h1 align="center"><img src="assets/logo.svg" alt="transfuse" width="720"></h1>

Cross-machine sync for AI coding agent skills and `AGENTS.md` instructions — written in [Blood](https://blood-lang.org).

## Goals

- **Sync skills across Windows, macOS, and Linux** (headless servers & desktops) without a Git repo.
- **Per-machine enable/disable** for individual skills, manageable on any peer from any machine.
- **Composable `AGENTS.md`**: one synced base document + machine-local append, compiled per agent target with drift protection.
- **Updateable skills**: interoperates with `npx skills` (`vercel-labs/skills`) and `claude plugin` installs, plus custom authored skills.
- **Real-time self-updating**: background daemon receives push updates over SSE and re-materializes automatically.
- **Headless CLI/TUI + Native Desktop GUI**: one Blood codebase (`pkg/tui` for headless, `pkg/ui` for desktop, `transfuse serve` for the self-hosted hub).

## Install

Prebuilt signed releases install `transfuse` (and `transfuse-gui` as a sibling when enabled) so built-in self-updates upgrade both together:

```sh
# macOS (CLI + ~/Applications/Transfuse.app) / Linux (CLI only by default)
curl -fsSL https://transfuse-releases.dstyv.lol/install.sh | sh

# Linux desktop (adds transfuse-gui + .desktop launcher; requires wgpu-native)
curl -fsSL https://transfuse-releases.dstyv.lol/install.sh | sh -s -- --gui
```

```powershell
# Windows (PowerShell: CLI + GUI + Start Menu shortcut + Installed Apps entry)
irm https://transfuse-releases.dstyv.lol/install.ps1 | iex
```

## Architecture

See [DESIGN.md](./DESIGN.md) for the full technical specification (sync hub, Docker Compose deployment, auth/pairing flows, SQLite schema, `AgentSpec` registry, skill interop, and phased build plan).

## Phase 3

The headless `transfuse` package uses Blood 0.0.30. The workspace pins the
toolchain and the lockfile pins its first-party dependencies. The modules in
`src/core` handle local state, files and sync. The modules in `src/hub` handle
HTTP, SSE and the hub database. The entry point is in `src/cli`.

**Use test data only.** TLS and Ed25519 release-signature verification use
Blood's statically linked AWS-LC backends (`tls.awslc` and `crypto.awslc`, with
no system OpenSSL dependency), rather than pure-Blood `tls.Unaudited`, but Blood
still marks its pre-1.0 cryptography and TLS bindings as unaudited.

### Build and run the desktop app

Install Blood 0.0.30 and Git. On macOS, install the Xcode command line tools.
On Ubuntu 24.04, run `sudo sh .github/linux-ui.sh` from the repository root.
The script installs Clang 19, Wayland, XCB, xkbcommon, FreeType, HarfBuzz,
Fontconfig, Vulkan and wgpu-native 29.0.1.1. It checks the wgpu download
for x86-64 or ARM64 before installation.

The root workspace builds the CLI, terminal app, daemon and hub in one
executable. The desktop workspace in `gui/` builds a separate executable.
Both use the protocol and client in `gui/client/`. The root workspace and
Docker image need no desktop libraries.

```sh
mkdir -p "$HOME/.local/bin"
blood pkg fetch
blood build --release transfuse.main -o "$HOME/.local/bin/transfuse"
(
  cd gui
  if [ "$(uname -s)" = Linux ] && command -v clang-19 >/dev/null 2>&1; then export BLOOD_CC=clang-19; fi
  blood pkg fetch
  blood check
  blood test
  blood lint
  blood build --release transfuse.gui.main -o "$HOME/.local/bin/transfuse-gui"
)
"$HOME/.local/bin/transfuse-gui"
```

On Ubuntu 24.04, set `BLOOD_CC=clang-19` if the system default `clang` is older
than 19 (`pkg/ui` links Linux desktop libraries automatically via `.blood.deplibs`
in Blood 0.0.24+). Run the app in a graphical
session. Keep the two executables together or put `transfuse` on `PATH`.
If the daemon is offline, click **Start it**. Check
`~/.config/transfuse/daemon.log` if startup fails.

Enter the hub URL and compare the code on another enrolled machine, or select
**Use a code** for an invite or bootstrap code. Use ⌘K on macOS or Ctrl+K
on Linux to search. Use ⌘1 through ⌘5 or Ctrl+1 through Ctrl+5 to switch
views. In **Settings**, select the theme, set reduced motion, or save an
editor command such as `code --wait`. The app stores these preferences in
`~/.config/transfuse`. The initial motion setting uses
`TRANSFUSE_REDUCED_MOTION` if set. Use ⌘5 or Ctrl+5 to open **Settings**
even when the daemon is offline.

In **Skills**, the main list toggles this machine (orange switches) and shows a
fleet count such as `3/4`. The inspector lists **Enabled on machines** with
orange switches for this machine and blue switches for remote peers. In
**Machines**, select a machine to open its inspector and toggle any skill for
it. Remote switches require hub connectivity and apply when that peer next
syncs.

In **AGENTS.md**, select **Edit** to open a private draft. If the editor
command is blank, the app uses `VISUAL`, then `EDITOR`, then the system
editor. Save the draft in the editor to refresh the
preview. Select **Save** in transfuse to send it to the daemon. If the
source changed, compare the versions first. **Edit result** uses the same
editor for conflict decisions. The app removes draft files on normal exit.
See [the desktop design](UI_DESIGN.md#4-views).

On Windows, Blood 0.0.30 embeds the multi-resolution Count Sync icon
([`assets/icon.ico`](assets/icon.ico) for `transfuse.exe` and
[`gui/assets/icon.ico`](gui/assets/icon.ico) for `transfuse-gui.exe`, covering
16–256 px) and `VERSIONINFO` metadata directly from `package.blood` and
`gui/package.blood`; `pkg/ui`'s Win32 shell automatically loads embedded
resource ID `1` as the window icon across DPIs. On macOS and Linux, Blood UI
0.0.30 has no cross-platform runtime window or app icon API, so use these files
in a macOS app bundle or Linux `.desktop` launcher:
[`icon.svg`](assets/icon.svg) or [`icon-1024.png`](assets/icon-1024.png) for 48
pixels and up, `icon-32` and `icon-16` for smaller sizes, and
[`icon-mono.svg`](assets/icon-mono.svg) for a single color.

### Use the terminal app

Run `transfuse` without arguments in an interactive terminal. If the daemon
is offline, it reconnects automatically; press `s` to start it or `r` to retry.
On the sign-in screen, press `p` or `Enter` to enter the hub URL and pair, or
`i` to use an invite or bootstrap code. Compare the approval code on another
enrolled machine. With redirected input or output, the same command prints CLI
usage.

Press `1` through `4` to select Skills, AGENTS.md, Machines, or Conflicts.
Press `?` for help. Use Left and Right for skill filters or to open the
outbox and recent changes on the Conflicts tab. Mouse clicks select rows and
tabs, and the wheel scrolls. Orange identifies this machine. Press `m` on a
skill to toggle it across machines, or `Enter` on a machine to toggle its
skills. Use `b` and `e` to edit Base and Local; the editor command resolves
`$root/editor`, then `VISUAL`, `EDITOR`, and `vi`. The app sends changes to the
daemon and keeps a rejected draft in memory, where `d` discards it.

The shared client in `gui/client/src` handles subscriptions and tracks changes.
The terminal app in `src/term` uses Blood's terminal packages and has no GPU
dependency. See [the terminal design](UI_DESIGN.md#5-terminal).

### Start a hub

`compose.yaml` defines the `hub` service (port `8787`, persistent `transfuse-data`
volume at `/data`, built-in `/healthz` check, zero runtime secrets), ready for
reverse-proxied platforms such as **Coolify** (Docker Compose build pack with
`/compose.yaml` and domain `http://transfuse.dstyv.lol:8787`).

For a standalone host with automatic HTTPS via Caddy, layer `compose.caddy.yaml`
and set `DOMAIN` in a Compose `.env` file (with TCP ports 80 and 443 open):

```sh
docker compose -f compose.yaml -f compose.caddy.yaml up -d --build
docker compose logs hub
docker compose exec hub transfuse serve invite
```

With no enrolled machines, the hub prints a single-use bootstrap invite valid for
15 minutes. Protect the logs. The last command prints a new invite if needed.
For a local test, use `transfuse serve --bind 127.0.0.1:8787 --data ./data`.
Use HTTPS for remote connections.

### Enroll and sync

```sh
transfuse login https://sync.example.com --code "$INVITE" --name laptop
transfuse machines invite --ttl 10m
transfuse machines list
transfuse status --json
transfuse sync --watch
```

The invite TTL accepts seconds or a suffix such as `30s`, `10m` or `1h`.
The maximum is 24 hours.

Without `--code`, login displays a device code for five minutes. On another
enrolled machine, run `transfuse machines approve CODE` or
`transfuse machines deny CODE`. Every enrolled machine is a peer with the same
access. Use `transfuse machines revoke NAME` to disconnect a machine. You can
also use the machine ID. The hub rejects revoking this machine or the last
active machine.

### Credential storage

New logins use macOS Keychain, Windows Credential Manager or Linux Secret
Service. On Linux, install `libsecret-tools` for `/usr/bin/secret-tool` and
use a desktop session with D-Bus. The file
`~/.config/transfuse/credentials` stores a reference to the keychain item.
If the keychain is locked, unlock it to read the session.

If the store is unavailable at login, transfuse saves the session in the
same file with mode 0600 or a Windows owner-only access list. Headless Linux
uses this file by default. Existing credential files still work. Set
`TRANSFUSE_CREDENTIAL_STORE=file` before login and daemon startup to use only
files. This setting cannot read a keychain reference. End-to-end tests use
this setting and temporary homes.

### Sync changes

Run `transfuse sync` for one pass. Add `--watch` to keep listening. The client
uses SSE, then long polling, then timed retries. Offline publishes, shared
edits and toggles stay in the local SQLite outbox until sync sends them.
Only the latest offline base edit and the latest toggle for each skill are sent.
The status command counts all unsent requests. Use `transfuse outbox list` to
inspect their contents and errors. Sync skips requests the hub permanently
rejected. Use `transfuse outbox clear` to delete only those failed requests.

### Publish a skill

```sh
transfuse publish ./review --name review
transfuse list --disabled --json
transfuse enable review
transfuse list --enabled
transfuse disable review
transfuse enable review --machine laptop
transfuse list --machine laptop --enabled
```

Any peer can publish or import a directory containing `SKILL.md`.
`import` is an alias for `publish`. Use the same lowercase name for later
revisions. The client packs regular files and rejects links. By default,
enable and disable act on this machine and are offline-first: the change
applies immediately and queues for the hub. With `--machine <name|id>`, the
toggle goes live to the hub and applies on that peer when it next syncs;
`--machine all` targets every active machine. Toggling an offline remote
machine succeeds on the hub and takes effect when it reconnects. Any peer can
manage any active peer's enabled skills. On Windows, targets that link to the
canonical directory use NTFS junctions. If creation fails, transfuse tracks
a copy. When you disable a skill, transfuse verifies the junction target
before it removes the link. If the client detects an unmanaged directory
or a changed skill, move it to a safe location before retrying sync.

### Track an upstream skill

```sh
transfuse add owner/repo@main --skill review
transfuse add https://example.com/team/tools.git --subpath skills/deploy
transfuse add helper@market --kind claude-plugin --marketplace-source owner/market
transfuse check --json
transfuse update review
transfuse disable review
```

Any peer can add a skill. This enables it on that machine. For a
repository with several skills, specify the name or the exact directory.
The default ref is HEAD. The native GitHub client reads the commit, tree
and compressed archive. For a private repository, configure Git credentials.
Transfuse uses Git sparse checkout for other Git hosts and as a fallback
if GitHub denies access. Do not put credentials in the source URL.

Run `update` without names to update all tracked skills. Any peer daemon
checks the configured source before it publishes the new snapshot, and any
peer can run `update` manually. If a fetch or archive check fails, the hub
keeps the previous revision.

Use `--npx` with `add --skill NAME`, `check` or `update` to delegate explicitly.
The adapter stages each install in a temporary home. Native use needs no Node.js.
Transfuse updates the global skill lock under its file mutex. Disable removes
the managed entry. Keep Claude marketplaces configured on each machine.
The Claude CLI manages plugin files. When the CLI does not report an available
version, `check` can report `unknown`.

### Run the daemon

```sh
transfuse daemon run
transfuse daemon status --json
transfuse daemon install
transfuse daemon uninstall
transfuse discover
transfuse adopt ID
transfuse dismiss ID
```

Run the daemon in the foreground or install the per-user service. Installation
uses systemd, launchd or Task Scheduler. To inspect a definition without
registering it, use `daemon install --print --platform linux`, `macos` or
`windows`. The service starts the executable at its current path.

While the daemon owns the database, the CLI sends it local requests. The
daemon listens on `~/.config/transfuse/daemon.sock` with mode 0600 or a
user-restricted Windows named pipe. Each JSON-RPC 2.0 message has a four-byte
big-endian length and a 16 MiB limit. See [the local API](UI_DESIGN_ASTRA.md#7-local-json-rpc-contract).
[Phase 2B](UI_DESIGN.md#63-rpc-additions) adds target sizes, preview line
counts, skill summaries and machine switches. Conflict `parts` include clean
text in `resolved` and a null value for each open decision. The outbox
methods `outbox.retry` and `outbox.clear` accept a row's `op_id` as `id`.
By default, clear removes only failed requests. The desktop **Discard all**
action sends the confirmed list of operation IDs. The daemon rejects it if
the queue has changed.

The daemon watches instruction, skill and plugin directories. Use the ID from
`discover` to adopt a skill or dismiss that version. A changed fingerprint
makes the item visible again.

For tests, set `TRANSFUSE_GITHUB_API`, `TRANSFUSE_GITHUB_CODELOAD`,
`TRANSFUSE_CLAUDE` or `TRANSFUSE_NPX` to override the upstream hosts or CLI paths.

### Manage instructions and resolve conflicts

```sh
transfuse agents edit-base
transfuse agents edit-local
transfuse agents show --effective --agent cursor
transfuse agents drift
transfuse agents drift codex --import
transfuse agents drift claude --regenerate
transfuse conflicts
transfuse resolve ID --edit
```

Set the editor in `$root/editor`, `VISUAL`, or `EDITOR` (checked in that order,
then `vi`) to an executable with optional arguments, such as `code --wait`.
Use `transfuse edit-local` as a shortcut for `transfuse agents edit-local`.
Any peer can change the shared base.
Use `--effective --agent ID` to see the compiled file, which is pure Markdown
with no managed header (Cursor's `.mdc` keeps its `alwaysApply: true`
frontmatter).
`agents show --base` and `--local` display each input separately. Compiled
files are pure Markdown; drift protection relies on hashes stored in local
SQLite rather than markers in the file. The local append stays in
`~/.config/transfuse/AGENTS.local.md`. A changed instruction
file pauses that target. Inspect its backup before choosing `--import` to
append added lines to the local file or `--regenerate` to replace the target.
Import cannot remove lines from the shared base.

For a shared conflict, `--ours` selects the incoming edit, `--theirs` keeps
the hub head and `--abandon` closes the conflict without publishing.
For documents, `--edit` opens the merge with sections for your edit, the
common base and the hub version. Remove all conflict markers before you save.
For skills, `--edit` opens the incoming manifest, a JSON array of paths and
SHA-256 hashes of uploaded blobs.

### App updates and releases

```sh
transfuse version [--json]
transfuse upgrade --check [--json]
transfuse upgrade [VERSION]
```

`transfuse upgrade` updates the standalone `transfuse` binary (and sibling
`transfuse-gui` as a matched pair when present) from the signed static feed at
`https://transfuse-releases.dstyv.lol`. In the TUI press `V` for App Updates;
in `transfuse-gui` open **Settings → App Updates**.

Update policy defaults to `notify` and can be set to `auto` or `disable` (plus
optional **Install on quit**). Set `TRANSFUSE_DISABLE_AUTOUPDATE=1` to disable
background checks and auto-staging while keeping manual checks available. For
self-hosted feeds or tests, override `TRANSFUSE_UPDATE_URL` (and
`TRANSFUSE_UPDATE_PUBKEY` alongside a custom URL). Container, Homebrew,
system-package and read-only installs disable self-update automatically.

`licenses/` holds the license and notice texts of AWS-LC and Argon2, which the
`transfuse` binary links statically. Every CLI archive, Linux package, Windows
installer and Docker image includes them. When a Blood upgrade changes the pinned
versions, copy the new texts from `<blood pkg cache>/native/<sha256>/licenses/`.

To configure releases on Cloudflare R2 with 1Password:

1. Generate an offline Ed25519 keypair once: `python3 scripts/release.py keygen --out release.key`
2. Paste the printed `UPDATE_PUBKEY_HEX` into `gui/client/src/version.blood`, store the seed in 1Password (`Prod/transfuse-release` → `RELEASE_SIGNING_KEY`), and delete `release.key`.
3. Create the `Prod/transfuse-r2` item in 1Password with `R2_ENDPOINT_URL`, `R2_BUCKET`, `R2_ACCESS_KEY_ID`, and `R2_SECRET_ACCESS_KEY`, attach the custom domain `transfuse-releases.dstyv.lol` to the bucket, add the single `OP_SERVICE_ACCOUNT_TOKEN` secret to GitHub, keep `APP_VERSION` in `gui/client/src/version.blood` aligned with `version` in `package.blood` and `gui/package.blood` (verified by `python3 scripts/release.py verify-manifests`), and push a matching `vX.Y.Z` tag to trigger `.github/workflows/release.yml`. The release publishes only after CI has passed on `main` for the tagged commit. macOS CI runs nightly, or by hand with `gh workflow run ci.yml`.

### Verify

```sh
blood check
blood test
blood lint
docker compose config -q
docker compose -f compose.yaml -f compose.caddy.yaml config -q
python3 tests/e2e.py /path/to/transfuse
```

The last test uses a local executable, temporary homes and loopback listeners.
It checks pairing, machine status, skill publication, offline edits, conflict
resolution, long polling, SSE, revocation, upstream updates, lockfile changes,
plugin commands, discovery, daemon IPC, terminal sign-in, editor handoff
and service definitions. It does not
register an OS service.
