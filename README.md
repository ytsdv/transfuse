# transfuse

Cross-machine sync for AI coding agent skills and `AGENTS.md` instructions — written in [Blood](https://blood-lang.org).

## Goals

- **Sync skills across Windows, macOS, and Linux** (headless servers & desktops) without a Git repo.
- **Per-machine enable/disable** for individual skills.
- **Composable `AGENTS.md`**: one synced base document + machine-local append, compiled per agent target with drift protection.
- **Updateable skills**: interoperates with `npx skills` (`vercel-labs/skills`) and `claude plugin` installs, plus custom authored skills.
- **Real-time self-updating**: background daemon receives push updates over SSE and re-materializes automatically.
- **Headless CLI/TUI + Native Desktop GUI**: one Blood codebase (`pkg/tui` for headless, `pkg/ui` for desktop, `transfuse serve` for the self-hosted hub).

## Architecture

See [DESIGN.md](./DESIGN.md) for the full technical specification (sync hub, Docker Compose deployment, auth/pairing flows, SQLite schema, `AgentSpec` registry, skill interop, and phased build plan).

## Phase 1

The headless `transfuse` package uses Blood 0.0.23. The workspace pins the
toolchain and the lockfile pins its first-party dependencies. The modules in
`src/core` handle local state, files and sync. The modules in `src/hub` handle
HTTP, SSE and the hub database. The entry point is in `src/cli`.

**Use test data only.** Blood marks its cryptography and TLS libraries as
unaudited. The native upstream fetcher, plugin adapter, background service,
TUI and desktop app are later phases.

### Start a hub

Set `DOMAIN` in a Compose `.env` file to a DNS name that points to the host.
Allow inbound TCP on ports 80 and 443. Caddy handles HTTPS and flushes events
immediately. The hub stores `sync.db` and `blobs/` on the `hub` volume.

```sh
docker compose up -d
docker compose logs hub
docker compose exec hub transfuse serve invite --role full
```

With no enrolled machines, the hub prints a single-use full invite valid for
15 minutes. Protect the logs. The last command prints a new invite if needed.
For a local test, use `transfuse serve --bind 127.0.0.1:8787 --data ./data`.
Use HTTPS for remote connections.

### Enroll and sync

```sh
transfuse login https://sync.example.com --code "$INVITE" --name laptop
transfuse machines invite --role node --ttl 10m
transfuse machines list
transfuse status --json
transfuse sync --watch
```

Without `--code`, login displays a device code for five minutes. On a full
machine, run `transfuse machines approve CODE --role node` or
`transfuse machines deny CODE`. Approval defaults to node access.
Use `transfuse machines revoke NAME` to disconnect a machine. You can also
use the machine ID. The client stores credentials in
`~/.config/transfuse/credentials` with mode 0600.

Run `transfuse sync` for one pass. Add `--watch` to keep listening. The client
uses SSE, then long polling, then timed retries. Offline publishes, shared
edits and toggles stay in the local SQLite outbox until sync sends them.
The status command shows the number of pending requests.

### Publish a skill

```sh
transfuse publish ./review --name review
transfuse list --disabled --json
transfuse enable review
transfuse list --enabled
transfuse disable review
```

A full machine can publish or import a directory containing `SKILL.md`.
`import` is an alias for `publish`. Use the same lowercase name for later
revisions. The client packs regular files and rejects links. Each machine
controls its own enabled skills. If the client detects an unmanaged directory
or a changed skill, move it to a safe location before retrying sync.

### Manage instructions and resolve conflicts

```sh
transfuse agents edit-base
transfuse agents edit-local
transfuse agents show --effective
transfuse agents drift
transfuse agents drift codex --import
transfuse agents drift claude --regenerate
transfuse conflicts
transfuse resolve ID --edit
```

Set `EDITOR` to an executable. Only full machines can change the shared base.
`agents show --base` and `--local` display each input separately. The local
append stays in `~/.config/transfuse/AGENTS.local.md`. A changed instruction
file pauses that target. Inspect its backup before choosing `--import` to
append added lines to the local file or `--regenerate` to replace the target.
Import cannot remove lines from the shared base.

For a shared conflict, `--ours` selects the incoming edit, `--theirs` keeps
the hub head and `--abandon` closes the conflict without publishing.
`--edit` opens the incoming text or the skill manifest. A manifest is a JSON
array of paths and SHA-256 hashes of uploaded blobs.

### Verify

```sh
blood check
blood test
blood lint
docker compose config -q
python3 tests/e2e.py /path/to/transfuse
```

The last test uses a local executable, three temporary homes and a temporary
loopback listener. It checks login, approval, publish, per-machine state,
long polling, SSE, a shared edit and revocation.
