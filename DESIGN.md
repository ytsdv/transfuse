# Transfuse — Technical Specification

> **Status:** Initial design draft (v0.1)  
> **Language:** Blood (`0.0.21+`)  
> **Platforms:** Linux, macOS, Windows (desktop + headless servers)

---

## 1. Overview

`transfuse` synchronizes AI coding agent **skills** and **global instructions (`AGENTS.md`)** across multiple machines, with per-machine skill toggling from any peer, local instruction appending, automatic background updates, and first-class support for both headless servers (CLI/TUI) and desktops (native GUI).

### Non-Goals (v1)
- No Git repository as the sync transport.
- No per-agent-per-machine skill overrides (per-machine enable/disable is sufficient for v1).
- No user-extensible agent config files (`agents.toml`) for now; agent definitions live in a clean compiled-in registry.
- No Tailscale requirement (standard HTTPS behind a reverse proxy via Docker Compose).

---

## 2. System Architecture

One Blood workspace produces two binaries sharing a single `core` library:

1. **`transfuse`** (headless binary, zero GPU dependencies):
   - **CLI** (`login`, `status`, `list`, `enable`/`disable`, `add`, `update`, `edit-local`, `sync`, `conflicts`, `machines`, `daemon`)
   - **TUI** (`pkg/tui`) for interactive headless management over SSH
   - **Daemon** (`transfuse daemon run`) — single per-user owner of local state, file watching, SSE sync, and disk materialization
   - **Sync Hub** (`transfuse serve`) — lightweight self-hosted server deployed via Docker Compose
2. **`transfuse-gui`** (desktop app, `pkg/ui` + `pkg/ui.app`):
   - Native GPU-accelerated GUI for Linux, macOS, and Windows
   - Thin client over the local daemon's JSON-RPC socket / named pipe (never writes managed files directly)

```text
                ┌──────────────────────────────────────┐
                │  Docker Compose (always-on host)     │
                │  Caddy (HTTPS) ─▶ transfuse serve    │
                │  SQLite (bsqlite) + /data/blobs/     │
                └──────────────────┬───────────────────┘
                      HTTPS + SSE  │  (per-machine bearer token)
          ┌────────────────────────┴────────────────────────┐
          ▼                                                 ▼
┌──────────────────────┐                          ┌──────────────────────┐
│ Desktop (Win/Mac/Lin)│                          │ Headless Linux / VPS │
│ transfuse daemon     │                          │ transfuse daemon     │
│ ├── transfuse-gui    │                          │ └── transfuse CLI/TUI│
│ └── transfuse CLI    │                          │                      │
└──────────┬───────────┘                          └──────────┬───────────┘
           ▼                                                 ▼
  ~/.agents/skills/<name>                           ~/.agents/skills/<name>
  ~/.claude/skills/<name> (link/junction)           ~/.claude/skills/<name>
  Per-agent global AGENTS.md / CLAUDE.md            Per-agent global AGENTS.md
```

### Blood First-Party Packages Used
- `pkg/http` (HTTP/1.1+2 server/client, routing, SSE), `pkg/http.tls` (behind a narrow `service HttpTransport` layer)
- `pkg/bsqlite` / `pkg/sql` (hub & daemon storage; `sql.sqlite.Memory` for tests)
- `pkg/diff` (line-level three-way merges)
- `pkg/watch`, `pkg/walk` (local filesystem watching & directory traversal)
- `pkg/tar`, `pkg/zip`, `std.compress` (skill bundle packaging & GitHub tarball extraction)
- `pkg/jsonrpc` (local daemon IPC over Unix domain socket / Windows named pipe)
- `pkg/tui`, `pkg/ui`, `pkg/ui.app`, `pkg/fuzzy`, `pkg/schedule`

---

## 3. Hosting, Auth & Login Flows

### Deployment (Docker Compose)
- `transfuse serve` binds to `0.0.0.0:8787` inside the container with a single persistent `/data` volume (`sync.db` + `blobs/`).
- **Caddy** (or an existing reverse proxy such as Traefik/nginx with `proxy_buffering off` for SSE) terminates HTTPS in front of `transfuse serve`. Blood never terminates server-side TLS.

### Credentials & Peer Trust
- Every enrolled machine receives a **256-bit opaque bearer token** generated from the OS CSPRNG (e.g. `tf_live_<base64url>`).
- The hub stores only `SHA-256(token)` and validates with constant-time comparison (no JWTs, no passwords).
- **Peers, not roles:** every enrolled machine is a full peer. Any active peer can edit shared `base/AGENTS.md`, publish custom skills, trigger upstream updates, approve/revoke machines, and toggle skills on any active machine.
- **Revocation guardrails:** the hub blocks self-revocation (`Cannot revoke this machine`) and refuses to revoke the last active machine (`Cannot revoke the last active machine`), so a hub can never lock itself out of management.
- **Storage:** OS keychain on desktop (macOS Keychain / Windows Credential Manager / Linux Secret Service with `0600` fallback); `~/.config/transfuse/credentials` (`0600`) on headless machines.

### Login Scenarios

1. **First-Time Hub Bootstrap**
   - On first startup with `0` machines, `transfuse serve` prints a single-use bootstrap invite code (15-min TTL, e.g. `BOOT-7X4K-9M2Q`) to logs.
   - Re-mint anytime via `docker compose exec hub transfuse serve invite`.
   - Redeem in GUI or CLI (`transfuse login <url> --code <invite>`) → creates the first peer machine.

2. **Desktop GUI Login (Device-Code Flow)**
   - New GUI enters hub URL → `POST /api/v1/pair/start` → receives short pairing code (`K7M4-9P2X`, 5-min TTL) + in-memory `poll_secret` and starts long-polling `POST /api/v1/pair/poll`.
   - Any logged-in desktop peer receives an immediate SSE event and shows an approval banner (`[Approve]`, `[Deny]`). Logged-in CLIs can also run `transfuse machines approve K7M4-9P2X`.
   - On approval, the new GUI receives `{ machine_id, token }` once, saves it, opens SSE, and syncs.

3. **Headless SSH Login (Interactive)**
   - `transfuse login https://sync.example.com` runs the same device-code flow, prints `K7M4-9P2X`, waits for approval on your desktop GUI, writes credentials (`0600`), and starts syncing.

4. **Headless Scripted Login (One-Time Invite)**
   - Generate an invite code from desktop GUI or CLI (`transfuse machines invite --ttl 10m`).
   - Run `transfuse login https://sync.example.com --code INV-... --name prod-vps-1`.

5. **Revocation**
   - `transfuse machines revoke <name>` (or GUI button) sets `revoked_at`, immediately closes the machine's SSE stream, and rejects future requests with `401`.
   - The hub rejects revoking the calling machine or the last active machine.

---

## 4. Data Model & Sync Protocol

### Ordering & Conflict Rules
- **Server `seq`** (`change_log.seq`, monotonic `AUTOINCREMENT`): drives delta sync (`GET /api/v1/sync/changes?since=<seq>`) and SSE event IDs.
- **Per-entity `rev`** (`base_rev` optimistic CAS): used for shared mutable documents (`base/AGENTS.md`) and custom skill bundles.
- **Per-machine state:** scoped to `(machine_id, skill_id)`. Any active peer may toggle any active peer's skills. Rows are ordered by hub arrival (`updated_seq`, i.e. `change_log.seq`, last-write-wins) rather than client clocks, so clock skew cannot suppress a toggle; `Idempotency-Key` handles retries. Local toggles are **offline-first** (written locally immediately and queued in the outbox), while remote toggles are **live-only** (require hub connectivity; toggling an offline remote machine succeeds on the hub and applies when that machine reconnects).
- **Three-way merge, never silent LWW:**
  - When a `base/AGENTS.md` or custom-skill write has `base_rev < head_rev`, the hub runs `pkg/diff` 3-way merge against the stored `base_rev` ancestor.
  - Clean merge → advances `head_rev` with a merge revision.
  - True conflict → returns `409` and inserts an explicit `conflicts` row surfaced in CLI/TUI/GUI until resolved.

### Core Hub SQLite Schema

```sql
CREATE TABLE blobs (
  hash TEXT PRIMARY KEY, size INTEGER NOT NULL, created_at INTEGER NOT NULL
);
CREATE TABLE bundles (
  hash TEXT PRIMARY KEY, manifest_json TEXT NOT NULL, created_at INTEGER NOT NULL
);

CREATE TABLE skills (
  skill_id TEXT PRIMARY KEY,
  slug TEXT UNIQUE NOT NULL,
  kind TEXT NOT NULL CHECK(kind IN ('upstream', 'custom', 'claude_plugin')),
  title TEXT,
  created_at INTEGER NOT NULL,
  updated_seq INTEGER NOT NULL
);
CREATE TABLE skill_revs (
  skill_id TEXT NOT NULL, rev INTEGER NOT NULL,
  bundle_hash TEXT, parents_json TEXT, origin TEXT NOT NULL,
  created_by TEXT, created_seq INTEGER NOT NULL, created_at INTEGER NOT NULL,
  PRIMARY KEY (skill_id, rev)
);
CREATE TABLE skill_heads (
  skill_id TEXT PRIMARY KEY, head_rev INTEGER NOT NULL, updated_seq INTEGER NOT NULL
);
CREATE TABLE upstream_sources (
  skill_id TEXT PRIMARY KEY,
  source_kind TEXT NOT NULL,      -- 'vercel-skills' | 'git' | 'claude-plugin'
  source_url TEXT NOT NULL,
  subpath TEXT,
  track_ref TEXT,
  resolved_commit TEXT,
  upstream_folder_hash TEXT,      -- GitHub/Git tree SHA (npx skills compat)
  plugin_id TEXT,                 -- '<plugin>@<marketplace>' for Claude plugins
  marketplace_source TEXT,
  last_checked_at INTEGER
);

CREATE TABLE doc_revs (
  doc_id TEXT NOT NULL, rev INTEGER NOT NULL,
  parents_json TEXT, text_hash TEXT NOT NULL,
  author_machine TEXT, created_seq INTEGER NOT NULL, created_at INTEGER NOT NULL,
  PRIMARY KEY (doc_id, rev)
);
CREATE TABLE doc_heads (
  doc_id TEXT PRIMARY KEY, head_rev INTEGER NOT NULL, updated_seq INTEGER NOT NULL
);

CREATE TABLE machines (
  machine_id TEXT PRIMARY KEY, display_name TEXT NOT NULL,
  os TEXT NOT NULL, arch TEXT NOT NULL,
  token_hash BLOB UNIQUE NOT NULL,
  created_at INTEGER NOT NULL, last_seen_at INTEGER, last_seq INTEGER, revoked_at INTEGER
);
CREATE TABLE machine_skill_state (
  machine_id TEXT NOT NULL, skill_id TEXT NOT NULL,
  enabled INTEGER NOT NULL, updated_seq INTEGER NOT NULL,
  PRIMARY KEY (machine_id, skill_id)
);

CREATE TABLE pair_requests (
  pair_id TEXT PRIMARY KEY, code_hash BLOB UNIQUE NOT NULL,
  poll_secret_hash BLOB NOT NULL, display_name TEXT, os TEXT, arch TEXT,
  status TEXT NOT NULL CHECK(status IN ('pending','approved','denied','consumed')),
  issued_machine_id TEXT, issued_token_enc TEXT,
  created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL
);
CREATE TABLE invite_codes (
  code_hash BLOB PRIMARY KEY,
  created_by TEXT, created_at INTEGER NOT NULL, expires_at INTEGER NOT NULL, used_at INTEGER
);

CREATE TABLE conflicts (
  conflict_id TEXT PRIMARY KEY, entity_kind TEXT NOT NULL, entity_id TEXT NOT NULL,
  base_rev INTEGER, head_rev_at_detect INTEGER NOT NULL,
  incoming_json TEXT NOT NULL, detail_json TEXT NOT NULL,
  author_machine TEXT, status TEXT NOT NULL CHECK(status IN ('open','resolved','abandoned')),
  created_seq INTEGER NOT NULL, resolved_seq INTEGER, resolved_by TEXT
);
CREATE TABLE change_log (
  seq INTEGER PRIMARY KEY AUTOINCREMENT,
  entity_kind TEXT NOT NULL, entity_id TEXT NOT NULL, op TEXT NOT NULL,
  machine_id TEXT, created_at INTEGER NOT NULL
);
CREATE TABLE client_requests (
  idem_key TEXT PRIMARY KEY, machine_id TEXT NOT NULL,
  created_at INTEGER NOT NULL, response_json TEXT NOT NULL
);
```

### HTTP + SSE API (`/api/v1`)
- **Pairing:** `POST /pair/start`, `POST /pair/poll`, `POST /pair/redeem`, `POST /pair/{code}/approve`, `POST /pair/{code}/deny`, `POST /invites`
- **Sync:** `GET /snapshot`, `GET /sync/changes?since=<seq>&wait=<0..25>`, `GET /events?since=<seq>` (SSE with `id: <seq>` + 15s heartbeat)
- **Blobs:** `GET /blobs/{sha256}`, `PUT /blobs/{sha256}` (idempotent, server verifies SHA-256)
- **Catalog & Docs:** `POST /skills`, `POST /skills/{id}/revs`, `PUT /skills/{id}/upstream`, `POST /docs/agents-base/revs`
- **Machine State:** `PUT /machines/{id}/skills/{skill_id}` (any active peer may toggle any active peer's skills; ordered by hub arrival `updated_seq`), `GET /machines`, `POST /machines/{id}/revoke` (blocks self-revocation and revoking the last active machine)
- **Conflicts:** `POST /conflicts/{id}/resolve`, `POST /conflicts/{id}/abandon`

All mutating endpoints accept `Idempotency-Key`. The daemon exposes a Blood `service SyncBackend` (`HubHttp` + `Loopback` layers) with SSE push → long-poll fallback → interval poll fallback, plus a local SQLite outbox for offline edits.

---

## 5. Updateable Skills & Native Tool Interop

### Provenance & Snapshots
Every skill in the catalog has both **provenance** and a **content-addressed snapshot** (`sha256` bundle):
- **`vercel-skills` / `git`:** Tracks `source`, `sourceUrl`, `track_ref`, `resolved_commit`, `skillPath`, and `upstream_folder_hash` (GitHub/Git tree SHA).
  - **Native Blood fetcher:** Resolves refs via GitHub Commits/Trees API and fetches `codeload.github.com` tarballs (or `git` sparse checkout fallback for non-GitHub/private repos) — **no Node.js required on headless servers**.
  - **Optional `npx skills` delegation:** On desktops with Node, `transfuse` can also delegate exotic sources to `npx skills check/update --json` and ingest the updated snapshot.
  - **Coherent lockfile:** When materializing enabled standalone skills into `~/.agents/skills/<name>`, `transfuse` updates `~/.agents/.skill-lock.json` under its `.lock` mutex (and removes entries when disabled so `npx skills update -g` does not resurrect disabled skills).
  - **Zero marker files inside skill folders:** Ownership and applied hashes live strictly in `transfuse`'s local SQLite DB so `npx skills`'s content hash stays clean.
- **`claude-plugin`:** Tracked at **plugin granularity** (`<plugin>@<marketplace>`, marketplace source, version, per-machine `enabled`).
  - Driven via `claude plugin list|install|update|enable|disable --json`.
  - Never syncs `~/.claude/plugins/` raw, and never duplicates a plugin's bundled skills as standalone entries.
- **`custom`:** User-authored skill folders snapshotted into content-addressed bundles and synced with revision history + 3-way merge.

### Parent-Directory Watcher (`pkg/watch`)
The daemon watches `~/.agents`, `~/.agents/skills`, `~/.claude/skills`, and `~/.claude/plugins` (parent dirs so atomic renames don't break watches). Skills installed directly with `npx skills add -g` or `claude plugin install` are detected and offered for adoption into the synced catalog.

---

## 6. Composable `AGENTS.md`

For each detected agent target, the daemon compiles a deterministic Markdown file:

```text
base/AGENTS.md (synced via hub)
  + "\n"
  + ~/.config/transfuse/AGENTS.local.md (machine-private, never synced)
```

- **Pure Markdown output:** compiled `AGENTS.md` / `CLAUDE.md` files contain no managed-comment header. The extra separator newline is omitted when either `base` or `local` is empty, so the joined text is exactly `base`, `local`, or `base + "\n" + local`.
- Cursor's `.mdc` target keeps its `---\nalwaysApply: true\n---\n` frontmatter prefix; it is not part of the Markdown formats.
- Written atomically (temp file + fsync + OS-appropriate replace) as a real file (never symlinked, since Claude's Edit/Write tools refuse symlinked `CLAUDE.md`).
- **Drift protection:** Relies strictly on local SQLite content hashes. Before writing, compare the on-disk file hash to the last applied hash recorded in local SQLite. If externally modified, back it up, pause updates for that target only, and prompt to **merge the edit into `base/AGENTS.md`**, **import added lines into `AGENTS.local.md`** or **regenerate**. Never silently overwrite. The Base merge is three-way (last applied text, file on disk, current Base), so newer Base edits survive. Overlapping edits fail with a reason.
- Warns if compiled output exceeds an agent's configured `max_bytes` budget or if a shadow file (e.g. `~/.codex/AGENTS.override.md`) exists.

---

## 7. Built-In Declarative `AgentSpec` Primitive

Agent definitions are compiled-in data structs in `core/agents.blood` — easy to extend in code without touching materialization logic:

```blood
pub enum SkillPlacement {
    ReadsCanonical,        // reads ~/.agents/skills directly (no links needed)
    SymlinkToCanonical,    // per-skill relative symlink (POSIX) / junction or copy (Windows)
    CopyFromCanonical,     // tracked copy for agents without symlink/junction support
}

pub enum InstructionFormat {
    Markdown,
    MdcAlwaysApply,        // e.g. Cursor CLI .mdc frontmatter wrapper
}

pub struct AgentSpec {
    id: str
    display_name: str
    detect_envs: Vec<str>
    detect_dirs: Vec<str>
    detect_bins: Vec<str>
    skill_placement: SkillPlacement
    skill_root: Option<str>         // None when ReadsCanonical
    reserved_entries: Vec<str>      // never touch (e.g. Claude "synced", ".trash")
    instruction_path: Option<str>
    instruction_format: InstructionFormat
    shadow_paths: Vec<str>
    max_instruction_bytes: u64
    plugin_adapter: Option<PluginAdapterKind>
}
```

### Initial Built-In Targets
| Agent | Skills Placement | Global Instructions | Notes |
|---|---|---|---|
| **Claude Code** | `SymlinkToCanonical` → `~/.claude/skills` | `~/.claude/CLAUDE.md` | Respects `CLAUDE_CONFIG_DIR`; reserves `synced`, `.trash`; `claude-cli` plugin adapter |
| **Codex CLI** | `ReadsCanonical` (`~/.agents/skills`) | `~/.codex/AGENTS.md` | Respects `CODEX_HOME`; warns on `AGENTS.override.md`; 32 KiB budget |
| **OpenCode** | `ReadsCanonical` (`~/.agents/skills`) | `~/.config/opencode/AGENTS.md` | — |
| **Cursor** | `ReadsCanonical` (`~/.agents/skills`) | `~/.cursor/rules/transfuse.mdc` | `MdcAlwaysApply` for CLI |
| **Antigravity** | `SymlinkToCanonical` → `~/.gemini/config/skills` | `~/.gemini/AGENTS.md` | 24 KB rule limit |
| **Gemini CLI** | `ReadsCanonical` (`~/.agents/skills`) | `~/.gemini/GEMINI.md` | — |
| **GitHub Copilot** | `ReadsCanonical` (`~/.agents/skills`) | `~/.copilot/copilot-instructions.md` | — |

On Windows, `SymlinkToCanonical` creates NTFS **directory junctions** (no elevation/Developer Mode required) and falls back to tracked copies when junctions aren't available.

---

## 8. CLI, TUI & Desktop GUI Surface

### Core CLI Commands
- `transfuse serve [--bind 0.0.0.0:8787] [--data /data]` / `serve invite`
- `transfuse login <url> [--code INV-...] [--name NAME]`
- `transfuse status [--json]`
- `transfuse list [--machine <name|id>] [--enabled | --disabled] [--json]`
- `transfuse enable <skill...> [--machine <name|id|all>]` / `transfuse disable <skill...> [--machine <name|id|all>]`
- `transfuse add <owner/repo[@ref]> [--skill NAME]` / `transfuse update [skill...]` / `transfuse check`
- `transfuse agents show [--base | --local | --effective]` / `transfuse agents edit-base` / `transfuse agents edit-local`
- `transfuse sync` / `transfuse conflicts` / `transfuse resolve <id> [--ours | --theirs | --edit]`
- `transfuse machines list | approve <code> | invite | revoke <name>`
- `transfuse daemon status | install | uninstall | run`
- `transfuse` (no args in TTY) → launches **`pkg/tui`** (80×24 SSH-friendly: Skills, `AGENTS.md`, Machines, Conflicts tabs; `m` on a skill toggles it across machines, `Enter` on a machine toggles its skills)

Without `--machine`, `enable`/`disable` act on this machine and stay offline-first (queued in the outbox). `--machine` targeting another peer is live-only and requires hub connectivity; `--machine all` applies to every active peer, using the offline-first path for this machine and live updates for the rest.

### Desktop GUI (`transfuse-gui`)
- Built in Blood (`pkg/ui` + `pkg/ui.app`), speaking to the local daemon via JSON-RPC.
- Views: **Skills** (search + toggle list + update badges, focused on this machine with a fleet count badge), **`AGENTS.md`** (one formatted document with Base and Local tabs + agent list; a dialog per agent shows the daemon-rendered file or the outside edit as a diff), **Machines** (approval banners, invite generator, machine list + Machine Inspector for per-machine skill switches, revoke with self/last-machine guards), **Sync & Conflicts** (3-way diff resolution).
- The Skills Inspector adds an **"Enabled on machines"** section: orange switches for this machine, blue switches for remote peers (live-only, disabled while offline), with `All`/`None` quick actions. The Machines view has a right-hand Machine Inspector listing every skill with switches for the selected machine.

---

## 9. Phased Roadmap

1. **Phase 1 — Core, Hub & Headless CLI:**
   - Blood workspace (`core`, `cli`, `hub`), `bsqlite` schema, blob store, `AgentSpec` registry, `AGENTS.md` compiler + drift detection, canonical skill materializer, `transfuse serve` + `compose.yaml`, pairing/auth, SSE sync + outbox, and unit/simulation tests on `MemFs` + in-memory SQLite.
2. **Phase 2 — Updateable Skills, Daemon & TUI:**
   - Native GitHub/Git skill fetcher + `.skill-lock.json` interop, `claude plugin --json` adapter, `pkg/watch` importer, OS service installers (`systemd --user`, `launchd`, Windows Scheduled Task), and `pkg/tui`.
3. **Phase 3 — Desktop GUI & Cross-Platform Releases:**
   - `transfuse-gui` (`pkg/ui` + `pkg/ui.app`), OS keychain credential storage, Windows junction/atomic-replace verification, and CI builds for Linux, macOS, and Windows.
