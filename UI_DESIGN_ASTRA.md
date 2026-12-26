# transfuse · Desktop and terminal design

**Proposed interface for phases 2 and 3.** Start on Skills. Keep the machine name in sight. For each change, show where it will apply, what is on disk now and what still needs the hub. A switch affects this machine. A published revision can affect every machine. A Local Append stays here.

[Technical design](DESIGN.md) · [Phase 1 commands](README.md) · [App mark](assets/icon.svg)

## 1. Visual direction

Use the white semibold T on the original `#ea580c` rounded square. Use it once, at 24 pt in the rail, and at 40 pt on the login screen. Keep the 14/64 corner ratio. Use warm charcoal, paper and a single orange selection edge. Reserve the strongest color for the next action. Use one surface for a list, thin dividers between rows and aligned columns for numbers. No gradients, glass, dashboard tiles or animated connection dots.

| Reference | Apply in transfuse |
| --- | --- |
| [Made with Blood project index](https://madewithblood.com/) | Put filters and counts above a compact index. Keep the source next to the name. |
| [bterm](https://github.com/anomalyco/blood/tree/v0.0.21/apps/bterm) | Keep a command palette and split panes. Restore focus to the same item on close. |
| [bmd](https://github.com/anomalyco/blood/tree/v0.0.21/apps/bmd) and [bbat](https://github.com/anomalyco/blood/tree/v0.0.21/apps/bbat) | Let headings organize text. Keep change marks in a gutter so the actual bytes stay legible. |
| [bdu](https://github.com/anomalyco/blood/tree/v0.0.21/apps/bdu) | Paint the shell first. Stream results. Keep movement and quit available during I/O. |
| [Fleam disk analyzer](https://github.com/diegoarff/fleam) | Show the affected items beside the action. Review changes before replacing a file or removing access. |

### Blood baseline

The [0.0.21 guide](https://github.com/anomalyco/blood/blob/v0.0.21/docs/guide/ui.md) and [release signatures](https://github.com/anomalyco/blood/releases/tag/v0.0.21) define the baseline. This Mac and the Phase 1 workspace use **0.0.23**. Check names against `blood guide ui` and `~/.blood/default/share/skill/pkg.sig`. The bundled examples cover language and CLI use. The UI guide has the small switch app. The theme below passed `blood check` and file-level `blood lint` with the 0.0.21 macOS release and the installed 0.0.23 compiler.

Keep `ui`, `ui.app` and `ui.tokens` in the desktop package. `ui.kit` is a namespace in `ui`. The headless package uses `tui`, `terminal` and `ui.tokens` without the desktop renderer. Share the reducer, search and protocol. Names in the view trees below describe application parts. Lowercase calls refer to Blood APIs.

## 2. Theme and components

Default to Dark. Offer Light in the command palette. Save the choice locally. Pass `ui.tokens.Theme.Dark` or `.Light` to the window and kit. Use a matching `ui.tokens.ThemeSpec` for application styles. Kit controls accept the enum and retain their built-in colors. Use `v.button_styled` for a custom primary action.

| Role in `ui.tokens` | Dark | Light | Application |
| --- | --- | --- | --- |
| Tone.Sunken | #101112 | #F0EFEC | Rail, editor well |
| Tone.Base | #171819 | #FAF9F7 | Work area |
| Tone.Raised | #202123 | #FFFFFF | Controls, inspector |
| Tone.Overlay | #292A2D | #FFFFFF | Dialog, palette |
| Tone.Selected | #38261D | #FFE8D9 | Current row, pressed control |
| Ink.Text | #F5F3EF | #201E1C | Titles, text, code |
| Ink.Quiet | #C1BEB9 | #504C48 | Paths, secondary labels, offline |
| Ink.Faint | #A6A39F | #655F59 | Metadata, inactive hints |
| Ink.Accent / focus | #FF995E | #9A3705 | Active edge, action label, focus |
| Ink.Link | #85C8FF | #155995 | Links, syncing and pending |
| Ink.Ok | #72D6A2 | #12603C | Synced, inserted lines |
| Ink.Warn | #F7C46A | #794600 | Drift, budget warning |
| Ink.Danger | #FF9693 | #A41F30 | Conflict, revoked, removed lines |
| Border | #414246 | #D6D2CE | Decorative rule |
| Update available | #C7A7FF | #6539A2 | Application color outside the ink table |
| Brand fill / text | #EA580C / #16100D | #EA580C / #16100D | Primary button, one per region |

Pair color with a word and a mark. Use `= Synced`, `~ Syncing`, `... Queued`, `^ Update`, `! Drift`, `!= Conflict`, `x Revoked` and `- Offline`. A filled dot plus transport name means connected. An empty dot plus Offline means disconnected. Show queued count separately. Never let a successful transport state hide a paused file.

- Use `ui.tokens` constants `SPACE_XS`, `SPACE_SM`, `SPACE_MD`, `SPACE_LG`, `SPACE_XL` and `SPACE_2XL` for 4/8/12/16/24/32 pt. Apply 4 within labels, 8 between controls, 12 inside rows, 16 between groups, 24 at page edges and 32 around login. Set `ui.Box.gap` and `pad` with `ui.Insets.xy` or `.all`. Explicit box padding takes precedence over style padding.
- Use `RADIUS_NONE`, `RADIUS_SM`, `RADIUS_MD`, `RADIUS_LG` and `RADIUS_XL` for 0/4/6/8/12 pt on tables, tags, controls, panels and dialogs. Round a role pill to half its height. Use `BORDER_HAIRLINE` (1 pt) for separators. Reserve 2 pt for `BORDER_FOCUS` plus a 2 pt gap around keyboard focus. Draw this on a wrapper so the content stays fixed. Use Quiet for essential control outlines.
- Use `ui.Font.sized(pt, face)`. Set page titles to 20/28 semibold, group labels to 14/20 semibold, body to 13/20 regular and metadata to 12/16 regular. The second number is the target line box in pt. Use `ui.FACE_REGULAR` and `ui.FACE_SEMIBOLD` for sans. Use `ui.FACE_MONO` at 13/20 for slugs, paths, hashes, `AGENTS.md` and diffs, 28/36 for pairing codes. Use `ui.FACE_TABULAR_MONO` for sequences and timers. Allow for larger measured text.
- Keep rows flat. Use `shadow_blur: 20.0, shadow_dy: 6.0, shadow_alpha: 0.22` only on dialogs. Hover uses Raised, press uses Selected. Give the primary button `#FA752C` on hover and `#D9500A` on press. Keep the label dark. Show focus in addition to selection. Use instant state changes. Respect reduced motion.

### `ui_theme.blood` blueprint

Place this file in a Blood package named `transfuse_gui` with `ui` and `ui.tokens` dependencies. The arrays follow [ThemeSpec slot order](https://github.com/anomalyco/blood/blob/v0.0.21/pkg/ui/tokens/spec.blood). All colors are packed sRGB. Convert them with `ui.Color.from_rgb`.

```blood
namespace transfuse_gui

pub fn palette(mode: ui.tokens.Theme) -> ui.tokens.ThemeSpec {
    match mode {
        .Dark => ui.tokens.ThemeSpec {
            tones: [0x101112, 0x171819, 0x202123, 0x292a2d, 0x38261d],
            inks: [0xf5f3ef, 0xc1beb9, 0xa6a39f, 0xff995e,
                   0x85c8ff, 0x72d6a2, 0xf7c46a, 0xff9693],
            is_dark: true, border_rgb: 0x414246, border_alpha: 1.0, focus_rgb: 0xff995e,
        },
        .Light => ui.tokens.ThemeSpec {
            tones: [0xf0efec, 0xfaf9f7, 0xffffff, 0xffffff, 0xffe8d9],
            inks: [0x201e1c, 0x504c48, 0x655f59, 0x9a3705,
                   0x155995, 0x12603c, 0x794600, 0xa41f30],
            is_dark: false, border_rgb: 0xd6d2ce, border_alpha: 1.0, focus_rgb: 0x9a3705,
        },
    }
}

pub fn panel(p: ui.tokens.ThemeSpec) -> ui.Style {
    ui.Style {
        bg: .Some(ui.Color.from_rgb(p.tone_rgb(.Raised), 1.0)),
        color: .Some(ui.Color.from_rgb(p.ink_rgb(.Text), 1.0)),
        border: .Some(ui.Color.from_rgb(p.border_rgb, p.border_alpha)),
        border_w: ui.tokens.BORDER_HAIRLINE,
        radius: ui.tokens.RADIUS_LG,
        pad: ui.Insets.all(ui.tokens.SPACE_MD),
        font: ui.Font.sized(13.0, ui.FACE_REGULAR),
    }
}

pub fn primary() -> ui.Style {
    ui.Style {
        bg: .Some(ui.Color.from_rgb(0xea580c, 1.0)),
        hover_bg: .Some(ui.Color.from_rgb(0xfa752c, 1.0)),
        pressed_bg: .Some(ui.Color.from_rgb(0xd9500a, 1.0)),
        color: .Some(ui.Color.from_rgb(0x16100d, 1.0)),
        radius: ui.tokens.RADIUS_MD,
        pad: ui.Insets.xy(ui.tokens.SPACE_MD, ui.tokens.SPACE_SM),
        font: ui.Font.sized(13.0, ui.FACE_SEMIBOLD),
    }
}
```

In `draw`, call `let action = v.style(primary())` once and use `v.button_styled("add", "Add Skill", action, .OpenAdd)` with the app's message enum. Pass `v.style(panel(p))` as `ui.Box.style`. Recreate style IDs each frame. Keep document IDs, row keys and focus IDs stable across frames.

## 3. Desktop shell

Use native title bar, resize, minimize and close. Title the window “transfuse”. Start at 1184 × 780 pt, minimum 840 × 600. Use `ui.app.Runner.open<WinId, Msg>()`, `defer r.close()` and `r.next(mut state, shell, draw, update)` under `ui.WindowHost`. Declare one `shell.window_with` using `ui.app.WindowSpec`, `kind: .Standard` with `initial_size` and `min: .Some(...)`, and the selected `theme`. The shorter `ui.app.run` opens a standard dark window and lacks these options.

```text
+----------------------------------------------------------------------------+
| [T] transfuse | * https://sync.example.com  SSE   atlas [full]  [1] [Sync] |
|               |                                                  [Find ^K] |
| > Skills      +------------------------------------------------------------+
|   AGENTS.md   | Skills                                          [Add Skill]|
|   Machines  1 |                                                            |
|   Sync      2 |                         Current view                       |
|               |                                                            |
|   [Light]     |                                                            |
+----------------------------------------------------------------------------+
```

Tree · `v.stack` → `v.row` (rail, `v.col` (status strip, active view)) and optional blocking overlay. The wireframe wraps Find for print. Keep one 48 pt status row in the app. Use a 176 pt rail and 36 pt navigation rows. Below 1040 pt use a 56 pt numbered rail with accessible names and tooltips, shorter hub host and compact Find button. Show the complete URL on focus. Strip order is transport dot and address, transport label, machine and role, approvals, Sync now, Find. Select the connection to open Sync. The approval count opens the oldest live request. Hide zero counts. The Sync count includes open conflicts and paused targets. Manual sync joins an active run.

**Interaction model.** Keep the latest daemon snapshot, outstanding actions by ID and local presentation state separate. Read the IPC stream off the drawing thread. Send results to the reducer. On Unix use `shell.fd` for a readable descriptor. A named-pipe reader can post to an inbox drained by `shell.every`. Use `shell.at` for expiry. Draw from state alone. Never perform file I/O or wait for the hub in `draw`. Retain the selected ID, scroll position, filters and drafts on updates. If a row disappears, select its next neighbor, then its previous one.

Use `v.key` with platform modifiers. Use ⌘K on macOS or Ctrl+K elsewhere for global search. With the same modifier, 1–4 selects a view, F finds in the current view, S saves the active editor and R syncs. Global search ranks skills, targets, authorized machines and actions. Enter navigates or opens a review. A search result cannot approve, overwrite or revoke directly.

Tab and Shift+Tab move through rail, strip, toolbar, content and inspector. Arrows move within groups. Space changes the focused switch. Enter opens detail. Escape closes the top layer. Keep text editing shortcuts in fields. Use `ui.Cmds.focus` with a stable `ui.Id`. For a modal, set `ui.Style.overlay` and `blocks_input`, limit tab order and shortcuts to the modal, focus the first field or Cancel, then restore the opener. Give each control a name that includes its subject. Announce state changes once. A push must never steal focus.

| State | Visible result and recovery |
| --- | --- |
| Starting | Paint the shell with “Connecting to local daemon”. Hold mutations. After 3 s show Retry and the daemon start command. |
| Unreachable or IPC lost | Label retained data “Last known”. Preserve drafts. Disable writes, reconnect with backoff and request a new snapshot. Never fall back to direct file writes. |
| Signed out | Show login. Hide cached data from other enrollments. |
| Connected | Show SSE, Long poll or Poll. A transport fallback alone does not mean Offline. Show last successful sync time and seq in Sync. |
| Offline | Show “Offline · 3 queued” and Retry. Allow local saves, cached toggles and shared edits that the daemon can persist. Disable live approvals, upstream fetches, invites, revokes and conflict submissions. |
| Revoked or invalid enrollment | Stop retries and freeze this enrollment's outbox. Offer Log in again. Never replay old requests as a new machine. Treat an invalid invite separately. |

### Login

```text
[T] Connect this machine
Hub URL    [https://sync.example.com                 ]
Name       [atlas                                    ]
[Device code] [One-time code]               [Continue]

Approve atlas on a full machine         K7M4-9P2X [Copy]
Waiting for approval                     04:32 [Cancel]
```

Tree · centered 440 pt `v.col` → `ui.kit.field` for URL and name, `ui.kit.segments` for method, conditional pane, action row. Keep `ui.TextField` state and apply `FieldChange` with `apply_change`. Accept HTTPS and local loopback HTTP for tests. Reject embedded credentials. Show validation next to the field.

1. Device code starts one request. Show the grouped code and ask the user to compare both screens. The daemon keeps the poll secret in memory and polls until success, denial, cancel or the five-minute deadline. Display remaining time from the deadline. On a network loss show Reconnecting and keep the clock running. Cancel stops local polling. The remote request can remain until expiry.
2. One-time code accepts a complete `BOOT-...` or `INV-...` value. Mask it after paste. Bootstrap gives the first machine full access for a code valid for 15 minutes. An invite fixes the role and expiry. Redeem once. Clear the input on completion. On invalid, used or expired code, offer a new attempt.
3. On denial or expiry offer New code. Ignore late replies to a superseded attempt. On success the daemon saves credentials, opens the event stream and requests the first snapshot. Show “Loading skills” until it arrives. A credential storage failure needs an explicit retry. Never show a token.

## 4. Desktop views

### Skills

```text
Skills   12 enabled on atlas                          [List | Grid] [Add Skill]
[Find a skill or source...                                                   ]
[All 19] [Enabled] [Disabled] [Updates 2] [Upstream] [Custom] [Claude Plugins]
2 local installs found                                  [Review] [Dismiss]
-------------------------------------------------------------------------------
review        vercel-skills     main     ^ Update   [Update]   [On] | review
api-notes     custom            r8                  Synced     [On] | acme/tools
tools@lab     claude-plugin     2.4                 Disabled  [Off] | main  a209c5e
lint          git               v3                  Synced     [On] | Paths (3)
```

Tree · `v.col` → heading and `ui.kit.segments`, `ui.kit.field`, chip buttons, adoption notice, `v.row` (scrolling results, inspector). Use 48 pt rows by default. Grid uses `v.grid` with equal `ui.GridTrack.Fr` tracks, minimum card width 260 pt, 12 pt gaps, two lines and a 32 pt action row. Collapse to one column when needed. Use a 304 pt inspector when at least 520 pt remains for results. Otherwise open it as a sheet.

- All clears the single active chip. Apply the chip and query together. Count matches per chip before chip filtering. Upstream covers `vercel-skills` and `git`. Match slug, title, source and plugin ID with `fuzzy.Matcher.new(.Smart)` and `score_only`. Sort by descending score, then slug. Sort an empty query by slug. Keep search local. Empty catalog offers Add Skill for full users. Empty search offers Clear filters.
- Row body opens details. Keep `ui.kit.switch_compact(mut v, key, label, checked, msg, mode)` separate. Name it “Enable review on atlas”. Switches write only this machine's desired state. Lock that switch until the daemon accepts or rejects. Then show Applied, Queued or a placement error alongside the desired value. Revert on rejection. Do not claim that a failed install is active.
- Show a provenance tag, current version or revision and a separate Update button only when a candidate exists. Show old and new ref or version before applying. Both roles can request an upstream update. Keep the prior snapshot on failure and offer Retry. A plugin is one unit, including its bundled skills. If the Claude adapter is missing, show the required command and disable its operations.
- Inspector shows source URL, tracked ref, resolved commit, folder hash, bundle SHA-256, revision and last check. Shorten hashes to 10 characters in rows. Copy the full value. List each detected agent, resolved path, canonical/link/junction/copy method and applied status. No per-agent switches.
- **Add Skill** opens a 480 pt modal. Resolve `owner/repo[@ref]`, select one skill if several match, review slug, source and pinned commit, then Add. Show duplicate, invalid ref, access and network errors in place. A duplicate links to the existing entry. A separate Publish folder action uses the daemon to validate a custom folder with `SKILL.md`.
- `pkg/watch` events from parent directories trigger a daemon rescan. Exclude managed writes. Review lists new `npx skills` and `claude plugin` installs with path, origin and ownership change. Select explicitly and Adopt. Dismiss ignores the same fingerprint until it changes. Never duplicate a plugin child or replace an unmanaged directory by default. Only full machines can add, publish or adopt. Show the required role on a node.

### AGENTS.md composer

```text
AGENTS.md                                       Target [Codex CLI v]
! Drift in ~/.codex/AGENTS.md                This target is paused
Backup  ~/.config/transfuse/backups/codex-...                 [Copy path]
[Import diff into Local Append]  [View Diff]  [Regenerate]
+----------------------------------+--------------------------------------+
| Base   Shared    r18      [Save] | Effective   Preview       [Copy]     |
| Run the relevant tests.          | <!-- transfuse:managed v1 ... -->    |
|                                  | Run the relevant tests.              |
+----------------------------------+ Use the local container.             |
| Local Append   Private    [Save] |                                      |
| Use the local container.         | [########--------] 16,384 / 32,768 B |
+----------------------------------+--------------------------------------+
! AGENTS.override.md can override this file.                 [Show path]
```

Tree · `v.col` → target button and keyed list overlay, drift notice, `v.row` (48% input column, 52% preview), warning row. Split inputs 60/40. At less than 860 pt of content width, use Base / Local Append segments on the left. Keep Effective visible. Use separate `ui.SharedDocument` instances and `v.editor_in` with mono font and an editor owner. Use scrollable read-only lines for Effective and node Base. A node sees “Only full machines can edit Base. Use Local Append for this machine.”

- Keep draft and saved values separate. A 150 ms pause or target change requests a daemon preview with both inputs, target and draft generation. Discard stale generations. Keep the previous preview labeled Updating or Preview failed. Show the exact output, including the recipe comment, separator and Cursor frontmatter. Copy copies all bytes. A paused target shows the prospective output, with a link to the disk diff.
- Save each input separately. Base uses the revision at edit start. A newer remote base never replaces a dirty draft. Offer Compare. Local Append writes only `~/.config/transfuse/AGENTS.local.md` through local IPC. Never put it or Effective in hub traffic, outbox, search history or logs. Prompt Save / Discard / Cancel before losing drafts.
- Read destinations, overrides and limits from [the registry](src/core/agents.blood). List detected targets first. If none are detected, offer preview only. Respect `CLAUDE_CONFIG_DIR` and `CODEX_HOME`. Draw a 4 pt `v.rect` fill of `min(bytes / limit, 1)` for positive limits. Count final UTF-8 bytes. Warn at 90%, show excess bytes above 100%, never truncate. For zero show bytes only. A shadow file is a separate warning. Never remove it.

| Target | Default output | Budget |
| --- | --- | --- |
| Claude Code | `~/.claude/CLAUDE.md` | — |
| Codex CLI | `~/.codex/AGENTS.md`, check `AGENTS.override.md` | 32 KiB = 32,768 B |
| OpenCode | `~/.config/opencode/AGENTS.md` | — |
| Cursor | `~/.cursor/rules/transfuse.mdc` with `alwaysApply: true` | — |
| Antigravity | `~/.gemini/AGENTS.md` | 24 KB = 24,000 B |
| Gemini CLI | `~/.gemini/GEMINI.md` | — |
| GitHub Copilot | `~/.copilot/copilot-instructions.md` | — |

**Drift protection.** Keep the backup path and all three actions visible until the daemon confirms recovery. View Diff compares last applied bytes with disk. Import previews added lines only. Explain that deletions cannot remove Base lines and Local Append affects all local targets. Require review of unsaved local edits first. Disable import for a symlink. Regenerate confirms the exact path to replace and retains the backup. Recheck the disk hash before either operation. A new external edit cancels the action and refreshes the diff. A backup failure blocks replacement. Other targets continue to sync.

### Machines

```text
Machines                                                       [Generate Invite]
+-----------------------------------------------------------------------------+
| Pending 1 of 2    runner-3    Linux / arm64      K7M4-9P2X     expires 03:41|
| Compare this code on runner-3.    [Approve as Full] [Approve as Node] [Deny]|
+-----------------------------------------------------------------------------+
  Machine        Platform          Role      Last seen    Sync seq
* atlas (you)    macOS / arm64     full      now              718
o studio         Windows / x64     node      2 h ago          692       [Revoke]
```

Tree · `v.col` → title and invite action, pending request panel, scrolling `v.grid` with fixed role, sequence and action tracks and flexible name. At narrow widths put OS/arch and last seen under the name. A node sees only its own details and a permissions note.

- Show pending requests to full users on SSE receipt. Keep the count in the strip across views. Order by expiry and page with Previous / Next. Tie each action to the visible request ID. Compare the code on the requesting machine. Explain shared write and enrollment privileges before confirming Full. Confirm Deny. Never bind Enter on arrival to approval. Disable controls while sending. On expiry or a decision elsewhere remove that request, announce the result and return focus to the list.
- Label this machine. Show live presence only with evidence from the hub. Use “Unknown” for missing values. Provide absolute timestamps on focus. Revoke opens a confirmation with name, ID, role and “This machine will lose hub access. Local files will remain.” Default to Cancel. After success show Revoked, clear presence and disable actions. Prevent self-revocation in this view.
- **Generate Invite** uses Node / Full segments (Node selected), TTL in minutes (10 by default, 1–1440) and Generate. Show the resulting role, expiry and command once. Use `Runner.with_window` and `ui.Window.clipboard_write` for Copy. Confirm only on success. Copy command copies `transfuse login https://sync.example.com --code INV-...` with the real value. Quote arguments for the selected shell. Offer Copy code if shell quoting is unavailable. Warn that the clipboard and shell history can retain the code. Clear on close or expiry. Never put invites in the activity feed.

### Sync & Conflicts

```text
Daemon  Running    Hub  SSE    Last success 14:02:06    seq 718   [Sync now]
Outbox  2          review -> On      Base r18 -> queued          [Details]
Open    1          base/AGENTS.md    atlas vs studio             [Resolve]
Recent changes     718  14:02   studio   publish   base/AGENTS.md   r19
                   717  13:58   atlas    enable    review
-------------------------------------------------------------------------------
base/AGENTS.md     hunk 1 of 2                              [Previous] [Next]
Ancestor r18             | Ours  atlas             | Theirs  hub r19
  Run tests.             | + Run unit tests.       | + Run all tests.
Merged   1 unresolved    | Run unit tests before the full suite.
[Keep Ours] [Take Theirs] [Edit Merged]          [Abandon]    [Review & submit]
```

Tree · `v.col` → daemon panel, outbox, conflict list, recent events. Resolve replaces the lower area with a keyed `v.grid` of three read-only panes and one full-width merged `v.editor_in` below it. Under 960 pt of content width use Ancestor / Ours / Theirs segments above Merged. Keep the current hunk across switches.

1. Show attempts, last error, next retry and item status in outbox details. Sync now retries eligible work in order with the same idempotency keys. Remove a queued item after acknowledgment or transfer it to an open conflict on 409. Never retry a conflict as a fresh edit. Keep other entities moving. Show “No pending changes” for an empty queue. Order the feed by descending hub `seq` and show actor, operation, subject and revision. Preserve reading position on arrival.
2. A full user opens the stored `base_rev` ancestor, incoming edit (Ours, possibly from another machine) and hub head at detection (Theirs). Display author and revisions. The daemon uses `diff.merge_lines_3way` for text and `diff.group_hunks(diff.diff_lines(a, b), 3)` for each side against the ancestor. Align overlapping ancestor ranges, including insertions at the same offset. Keep gutter signs and line numbers outside copyable text. Previous (Shift+F7) and Next (F7) move between hunks.
3. Keep Ours and Take Theirs select the **whole entity**, with preview before submit. Edit Merged starts a draft with clean regions combined and conflicts marked. Require each open region to be reviewed. Disable submission while any marker remains. For custom bundles, compare the union of paths and show added, deleted, modified and binary entries. Choose a side or deletion per path. Edit UTF-8 files only. Upload changed blobs before submitting a validated manifest of paths and hashes. Never line-merge binary files.
4. Review shows the final diff against the head and the affected machines. Ours or edited content publishes a revision. Theirs closes as resolved and keeps the hub version. Abandon confirms that the request closes without publishing and records it as abandoned. Escape only closes the view. Retain the draft on error. If the head changed, require a fresh comparison and explicit resubmission. Never silently change what Theirs means. Nodes see sync diagnostics without shared conflict data.

## 5. Terminal · 80 × 24

Run `transfuse` without arguments in an interactive terminal. Let the TUI runtime manage the cursor and input mode. Use `tui.Runtime.new<Msg>(cols, rows, mode, caps, cfg)` and `tui.run(mut rt, mut state, config, wch, rx_ch, draw, on, on_event)`. Route daemon updates through the message channel and wake the loop. Return `.Redraw` when state changes and `.Quit` to leave. Use `v.col`, `v.row`, keyed `v.scroll`, `v.input_box` and `v.overlay`. Set `tui.Box` width and height explicitly with `.Fill` or `.Fixed { cells: n }`. Both default to Hug.

**Cell budget.** Rows 1–2 hold the header and tabs. Row 3 holds the query or context. Row 4 holds column names. Rows 5–20 hold 16 data lines. Rows 21–22 hold selection details. Row 23 holds status or an error. Row 24 always holds keys. Each line below has 80 ASCII cells including the two edge cells. There are no extra border rows. Skill widths inside the edges are 2 for selection, 26 for name, 18 for source, 10 for version, 8 for switch and 14 for state. These widths include padding.

```text
| transfuse   atlas [full]    sync.example.com   * SSE   seq 718   approvals 1 |
+ [1] Skills *    [2] AGENTS.md    [3] Machines    [4] Conflicts (1)           +
| / Find skills...       All 8    Enabled 5    Disabled 3    Updates 1         |
|  SKILL                     SOURCE            VERSION   HERE    STATE         |
|> review                    vercel-skills     main      [x]     ^ Update      |
|  api-notes                 custom            r8        [x]     = Synced      |
|  lint                      git               v3        [ ]     Disabled      |
|  tools@lab                 claude-plugin     2.4       [x]     = Synced      |
|  planning                  custom            r7        [x]     = Synced      |
|  tests                     git               v2        [ ]     Disabled      |
|  profiling                 custom            r3        [ ]     Disabled      |
|  writing                   git               main      [x]     = Synced      |
|                                                                              |
|                                                                              |
|                                                                              |
|                                                                              |
|                                                                              |
|                                                                              |
|                                                                              |
|                                                                              |
| review   acme/tools@main    a209c5e -> c1303b1                               |
| ~/.agents/skills/review   + 2 agent paths                                    |
| 1 of 8    0 queued    Last sync 14:02:06                                     |
+ j/k Move  Space Toggle  / Find  u Update  a Add  r Sync  ? Help  q Quit      +
```

```text
| transfuse   atlas [full]    sync.example.com   * SSE   seq 718   approvals 1 |
+ [1] Skills      [2] AGENTS.md    [3] Machines    [4] Conflicts (1) *         +
| base/AGENTS.md    1 of 1    Hunk 1/2    1 unresolved                         |
| LINE  SOURCE    TEXT                                                         |
|   23  Base r18    Run tests.                                                 |
|   23  Ours      + Run unit tests.                                            |
|   23  Theirs    + Run all tests.                                             |
|                                                                              |
| Merged draft                                                                 |
|   23    Run unit tests before the full suite.                                |
|                                                                              |
|   41  Base r18    Use the test database.                                     |
|   41  Ours      + Use SQLite.                                                |
|   41  Theirs    + Use a temporary database.                                  |
|                                                                              |
| Merged draft                                                                 |
|   41    [unresolved]                                                         |
|                                                                              |
|                                                                              |
|                                                                              |
| Ours = incoming from atlas    Theirs = hub r19 from studio                   |
| Whole file:  [o] Keep Ours  [t] Take Theirs  [e] Edit Merged  [x] Abandon    |
| Review before submit. Esc returns to the list.                               |
+ j/k Scroll   [/] Hunk   e Edit   Enter Review   r Sync   ? Help   q Quit     +
```

**Other tabs.** On AGENTS.md use row 3 for target, row 4 for Base / Local Append / Effective and the body for numbered lines. Put the byte count and shadow path in the two detail rows. For drift, use the first three body rows for the pause reason, backup and actions. On Machines put the oldest request, platform, countdown and code above the list. On Conflicts use row 3 for daemon and transport, then cycle Open / Outbox / Recent with Tab. Enter opens the selected record. On nodes hide Open and retain outbox and recent changes.

At **120 × 36** keep four top and four bottom rows. Use the 28 body rows for a 72-cell list, one divider and a 45-cell inspector between the edges. Give extra width to the inspector. In the resolver use three 38-cell input columns with two 2-cell gutters across 118 cells and Merged below. At intermediate sizes expand the list first. Below 80 × 24 drop secondary columns, open details full screen and keep the footer. Below 48 × 12 show the minimum-size message and Quit.

### Color, width and safety

Use `tui.Theme.from(mode, depth)` with the host's `terminal.ColorDepth`. Map app colors to `tui.Color.hex(rgb)` for Truecolor. Use the ANSI choices for C256 and C16 with `tui.Color.ansi(index)`. Keep the terminal background. Use the same text attributes on `tui.Style` and `tui.TextOptions`, for example `tui.TextOptions { foreground: tui.Color.ansi(2), bold: true }`. Pass text options to `v.text_untrusted`.

| State | ANSI | Mono or NO_COLOR |
| --- | --- | --- |
| Selected / action | 3 yellow, bold | `>` and reverse |
| Synced | 2 green | `=` |
| Syncing / queued | 6 cyan | `~` / `...` |
| Update | 5 magenta | `^` |
| Drift | 3 yellow | `!` and bold |
| Conflict / revoked | 1 red | `!=` / `x` and bold |
| Offline / metadata | default | `-` and label |

Use `│ ─ ┌ ┐ └ ┘` when each occupies one cell. Fall back to `| - +` for ASCII terminals. Draw the edge cells explicitly in these layouts. `tui.Box.border: .Single` adds its own edges, so use `.None` here. Use `terminal.sanitize` before measuring external text, flatten newlines in table cells, and use `str_width()` and `ui.tokens.fit(s, width, .Middle)` for paths. Preserve complete codes and counts. Use `v.text_untrusted` for all external content, including diff lines. No emoji or mouse required.

### Keys

| Context | Keys and result |
| --- | --- |
| Global | `1`–`4` select tabs. `h/l` or Left/Right moves between tabs, or panes inside detail. `j/k` or Down/Up moves one row. `g/G` first/last. PgUp/PgDn scroll. `r` syncs. `?` opens help. Escape backs out. `q` quits from the main screen. |
| Search | `/` focuses search. Enter accepts. Escape restores the previous query. While typing, printable keys go only to the field. |
| Skills | Space toggles here. `u` reviews an update. `a` adds. `f` cycles filters. Enter inspects. `w` reviews watched installs. |
| AGENTS.md | Tab cycles inputs and preview. `t` selects target. `e` edits the focused writable input. `v` views drift, `i` reviews import, `R` confirms regeneration. |
| Machines | `A` opens role choice, initially Node. `D` reviews denial. `i` creates an invite. `x` reviews revoke. Show the code again before confirmation. |
| Conflicts | `[` previous and `]` next hunk. `o` ours, `t` theirs, `e` edit merged, `x` abandon. Enter opens review. |
| Review | Show scope, subject and result. `y` confirms, `n` or Escape cancels. Hide unavailable actions from hints. Keep the reason in help. |

For `$EDITOR`, leave the event loop, restore cooked mode, cursor and main screen, then run the configured executable with a private temporary file. Use the selected draft only. On zero exit validate UTF-8 and show the diff before saving. On failure keep the original and allow recovery of the draft. Remove temporary data after use. Reenter the TUI with current dimensions, fetch a fresh snapshot and recheck the revision before submission. Never point the editor at a managed target.

## 6. CLI output

Print stable, left-aligned text columns and right-align numbers. Use the same state marks as the TUI. Keep full IDs in commands that expose them. Send prompts, progress and warnings to stderr. Avoid cursor controls or color in pipes. With no arguments and no TTY, print usage. Preserve raw document output for `agents show`.

```text
$ transfuse list
SKILL       HERE   REV  STATE
review      on      12  ^ Update
api-notes   off      8  Disabled

$ transfuse login https://sync.example.com --name runner-3
+-----------+
| K7M4-9P2X |
+-----------+
Compare this code on a full machine. Expires in 05:00.
```

Preserve the Phase 1 `status --json` object (`machine_id`, `role`, `last_seq`, `pending`, `drift`) and `list --json` array (`name`, `enabled`, `rev`). Emit one JSON value and newline on success, without ANSI, banners, logs or a spinner. On failure use nonzero exit and stderr. Keep credentials and poll secrets out of all display payloads. Only show a one-time code in the requesting flow.

## 7. Local JSON-RPC contract

**Proposed daemon interface.** Phase 1 has direct CLI operations. Add this interface when the daemon owns the local database, credential store, hub stream, outbox, watches and writes. The GUI and TUI must use the same local client. Use `jsonrpc.Client.call`, `jsonrpc.parse_message` for message routing and `jsonrpc.Server.handle_bytes` for requests. Frame each UTF-8 JSON-RPC 2.0 message with a four-byte unsigned big-endian byte length. Limit payloads to 16 MiB. Restrict the Unix socket or Windows named pipe to the current user.

### State and ordering

`view.subscribe({version:1})` atomically registers the connection and returns the full authorized state at cursor `n`. Send subsequent events after this reply. Use opaque string IDs, integer Unix seconds for times, byte counts for sizes and `null` for unknowns. Keep three counters distinct. Local `cursor` orders notifications for this subscription. Hub `seq` orders changes and can skip filtered events. An entity's `rev` guards edits. An enrollment change resets the subscription.

Each line below represents a separate framed message.

```jsonl
{"jsonrpc":"2.0","id":1,"method":"view.subscribe","params":{"version":1}}
{"jsonrpc":"2.0","id":1,"result":{"version":1,"cursor":40,"session":{"state":"ready","hub":"https://sync.example.com","machine_id":"m1","name":"atlas","role":"full"},"sync":{"transport":"sse","seq":718,"last_ok":1798308126,"running":false,"error":null},"skills":[],"targets":[],"discoveries":[],"machines":[],"approvals":[],"outbox":[],"changes":[],"conflicts":[]}}
{"jsonrpc":"2.0","method":"view.changed","params":{"cursor":41,"replace":{"approvals":[{"id":"p1","code":"K7M4-9P2X","name":"runner-3","os":"Linux","arch":"arm64","expires_at":1798308426}]}}}
```

Each `view.changed` replaces complete named sections in one reducer step. Omitted sections stay unchanged. An empty array clears a section. Coalesce before assigning the cursor. Drop duplicates. On a gap, restart, `view.reset` or reconnect, resubscribe and discard old connection replies. Key detail caches by ID and revision. Refresh stale open details. Keep unsaved drafts separate. Use `login.progress` for `{attempt_id,state,expires_at,reason}` on the initiating connection only. Use `operation.finished` for `{op_id,status,entity_id,error}`. These two transient notifications do not advance the view cursor. Recover durable status from the snapshot.

| Section | Row fields |
| --- | --- |
| skills | `id, slug, title, kind, source_kind, version, rev, enabled, applied, update, error` |
| targets | `id, name, detected, path, format, max_bytes, shadow, drift, backup, disk_hash` |
| discoveries | `id, fingerprint, path, source_kind, source, plugin_id` |
| machines | `id, name, os, arch, role, last_seen, last_seq, online, revoked_at` |
| approvals | `id, code, name, os, arch, expires_at`, full only |
| outbox | `op_id, subject, action, state, attempts, next_retry, error`, no bodies |
| changes | `seq, at, actor, kind, entity_id, op, rev`, newest 50, omit pairing events |
| conflicts | `id, kind, entity_id, base_rev, head_rev_at_detect, author, created_seq`, full only |

### Methods

Parameter names below are JSON object keys. Add a client-generated `op_id` to each mutation. Persist one idempotency key per accepted write and reuse it across retries. A command returns `{op_id,status}` with `applied`, `queued` or `running` unless a result is specified below. A queued receipt requires a durable local write. Use the latest view state for display. Never treat a receipt as proof of hub convergence.

| Method and parameters | Result or effect |
| --- | --- |
| `login.start(hub,name)`, `login.cancel(attempt_id)` | Start returns `{attempt_id,code,expires_at}`. Cancel stops polling. |
| `login.redeem(hub,name,code)` | Enroll once. Only the daemon receives credentials. |
| `sync.run()` | Join or start a pass. Update sync, changes and outbox. |
| `skills.get(id)` | Return source URL, ref, commit, version, hashes and placements `[{agent,path,method,state,error}]`. |
| `skills.setEnabled(id,enabled)` | Infer this machine from the session. Assign an absolute value. |
| `skills.inspect(source)`, `skills.add(source,slug,commit)` | Resolve candidates and commit. Add the reviewed selection. |
| `skills.publish(path,slug,base_rev)`, `skills.update(id,rev,candidate)` | Validate a local folder or request the reviewed upstream version. |
| `skills.adopt(id,fingerprint)`, `skills.dismiss(id,fingerprint)` | Recheck the discovery before changing ownership or suppressing it. |
| `agents.read()` | Return `{base,base_rev,local,local_hash}` over IPC only. |
| `agents.preview(target,base,local,generation)` | Return `{target,generation,text,bytes,max_bytes,shadow}` without writing. |
| `agents.saveBase(base_rev,text)`, `agents.saveLocal(local_hash,text)` | Queue only Base for the hub. Check the last local hash on a private save. Recompile detected targets. |
| `agents.diff(target,disk_hash)`, `agents.recover(target,disk_hash,local_hash,choice)` | Return backup, hunks and proposed additions. Recover with `import` or `regenerate`. |
| `machines.decide(id,decision,role)`, `machines.revoke(id)` | Full only, online. Use `approve` or `deny`. Omit role on denial. |
| `machines.invite(role,ttl_seconds)` | Full only. Return `{code,expires_at}` to the caller once. |
| `conflicts.get(id)`, `conflicts.file(id,path)` | Return revisions, three inputs, merge draft and hunks. For bundles return a path index, then fetch one file at a time. Use metadata for binary files. |
| `conflicts.resolve(id,head_rev,choice,content)`, `conflicts.abandon(id)` | Full only. Use `ours`, `theirs` or `edit`. For `edit`, send document text or a complete bundle array. Each file has `path` and either `text` (edited UTF-8) or `hash` (existing blob). Check the head again before commit. |

Use JSON-RPC errors with `data.kind`, `retryable`, optional `field` and `current_rev`. Map `-32602` to inline validation, `-32001` to invalid enrollment, `-32002` to forbidden, `-32003` to offline, `-32004` to stale revision or hash, `-32005` to expired request and `-32006` to conflict with `conflict_id`. Recheck authorization in the daemon and hub. Never queue destructive administrative actions.

### Integration gaps to close

- [Phase 1 hub](src/hub/api.blood) returns only ID, name and role for active machines. Extend the full-only response with platform, presence, sequence and revocation data. Supply a full-only pending request query with expiry and notify subscribers after each decision. Map the selected request ID to its live approval code in the daemon. A pending code event alone cannot restore the complete banner after reconnect.
- [Conflict storage](src/hub/revisions.blood) records incoming content and the detected head. Add authorized ancestor and file retrieval. For documents, decode the incoming string directly and fetch the head blob by the hash in `detail_json`. Include author and creation sequence in conflict rows. Check the expected head for all resolution choices. On stale head, refresh the comparison against the current revision before accepting a new decision.
- [Phase 1 CLI](src/cli/commands.blood) joins Base and Local for `show --effective`. The target preview must call the actual compiler to include wrappers and the recipe stamp. Populate provenance, candidate versions and discoveries from the Phase 2 adapters. Never fabricate missing values.

## 8. Acceptance checks for implementation

1. Exercise both schemes at minimum and default size with `ui.app.Runner.open_headless`. Tab through login, keyboard-only approval, switch and drift confirmation. Inject an approval while typing. The caret and draft must stay in place.
2. Use `tui.TestApp.new<Msg>(80, 24)` and `new_mono`. Compare `draw` and `text()` snapshots for all four tabs, wide names, combining characters, terminal escapes, no color and resize to 120 × 36. Check the last row after editor success and failure.
3. Pair a full desktop and a node over loopback. Test denial, expiry, an approval race and revocation. Queue a toggle offline and reconnect twice. Verify one change on the correct machine.
4. Save both inputs, inspect outgoing requests for local text, compare actual bytes to each target preview and test exact budget and one byte over. Edit a target twice during drift review. Require a new diff and preserve backups.
5. Produce clean and conflicting concurrent edits to Base and a custom bundle. Test changed head during review, binary deletion, all four resolution actions, stale notification recovery and node permission errors. Parse CLI JSON from a pipe with diagnostics on stderr.
