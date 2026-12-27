# transfuse: interface specification (Opus)

GUI (`transfuse-gui`, `pkg/ui`) and terminal (`pkg/tui`) design for Blood `0.0.23`.

| Evidence | Status |
|---|---|
| `ui_theme.blood` (§2.6) | Compiles on 0.0.23. Its 4 tests pass: contrast in both themes, layout and click routing |
| Terminal screens (§5) | Real `tui.TestApp` output at 80×24 and 120×36. 13 tests pass, `tui.audit_frame` reports nothing |
| Terminal run loop with `$EDITOR` (§5.9) | Compiles. Not run against a live terminal |
| GUI wireframes (§3, §4) | Drawn by hand. **No GUI pixel has been rendered.** This machine has no `wgpu-native`, Vulkan, Wayland or HarfBuzz headers |

Build with the workspace toolchain. Outside the workspace the default `blood` here is 0.0.21, whose
`ui` API differs (for example, it has no `ui.Font.tabular_digits`). A new package needs `toolchain: "0.0.23"`.

---

## 1. Direction

transfuse moves one set of instructions between several machines. Two questions come up on every
screen: **is this machine in step with the hub**, and **does this change stay here or go everywhere**.
The design answers both with one colour and one drawn element.

**Orange means "this machine".** The icon's `#ea580c` marks what belongs to the machine in front of
you: its name, its switches, its local instructions, its end of the connection. It never means
"primary", "warning" or "selected".

**Blue means another peer.** `#3b82f6` in dark mode and `#2563eb` in light mode mark switches for a
remote machine. Orange and blue never mix on the same switch: the main list switches this machine,
and per-machine switches elsewhere are orange for this machine and blue for peers.

**The line.** The header always shows a short line from the hub (neutral end) to this machine (orange
end). Its shape is the transport state.

```
 ●━━━━━━●   live       server events (SSE)
 ●╍ ╍ ╍ ●   polling    long poll or interval
 ●━━  ━━●   offline    the gap, with the number of changes waiting
```

**Healthy is silent.** A synced row shows no status. A list of eighteen skills with two updates shows
two marks. Any other state has a mark, a word and a colour, so colour is never the only signal.

### What comes from Blood, and what is ours

The surfaces, text greys, borders and status inks are Blood's own values from `ui.Theme` and `ui.kit`.
Kit dialogs, callouts and fields therefore sit flush beside our controls.
From the ecosystem:

- **bterm** keeps its accent for a few small marks and uses a deeper shade for the filled button. We do the same.
- **bdu** paints before any slow call finishes, marks selection with a left bar and puts its filter in the frame. We do the same.
- **Blood's `ui` sample app** uses one hairline-divided surface, a semibold title and a muted count. That is our list style.

We replace one thing. The kit's accent is fixed to Blood red `#dc2626`, which beside our danger colour
would read as an error. §2.5 lists the affected widgets.

### Rules

1. One filled button per view at most. Everything else is a quiet button or a row.
2. No control is an icon alone. Linux falls back to weak substitutes: `magnifyingglass` becomes `?`, `globe` becomes `o`.
3. Selection is a neutral fill. Orange stays free to mean "this machine".
4. Mono is for text a person compares or pastes: slugs, hashes, paths, codes. Sans is for the rest.
5. Motion only confirms a change. Nothing loops except a spinner during a request.
6. Copy names the thing and the action. The button that says "Update" leads to "Updated code-review".

---

## 2. Tokens

### 2.1 Colour

| Role | Dark | Light | Blood source |
|---|---|---|---|
| Canvas | `#111113` | `#ffffff` | `ui.Theme.bg` |
| Raised (sidebar, inspector, dialog) | `#18181b` | `#f4f4f5` | `ui.Theme.surface` |
| Well (code, editor) | `#0c0c0e` | `#fafafa` | `Skin.well` |
| Hover / selected / pressed | text over canvas at 4 / 7 / 10 % | same | `ui.Color.over_srgb` |
| Hairline | `#27272a` | `#e4e4e7` | `ui.Theme.border` |
| Text | `#f4f4f5` | `#18181b` | `ui.Theme.text` |
| Muted (secondary text) | `#a1a1aa` | `#52525b` | `ui.Theme.muted` |
| Subtle (placeholder, disabled, line numbers) | `#71717a` | `#71717a` | `ui.Theme.subtle` |
| **Machine** (non-text fill) | `#ea580c` | `#ea580c` | `MACHINE_RGB` |
| **Machine ink** (orange text) | `#fb8a4c` | `#b03c05` | `Skin.machine_ink` |
| **Remote** (remote peer switch) | `#3b82f6` | `#2563eb` | `Skin.remote` |
| **Commit** (filled button) | `#c2410c` | `#c2410c` | `COMMIT_RGB` |

Measured contrast:

| Pair | Ratio | Consequence |
|---|---|---|
| White on `#ea580c` | 3.56 | Fails AA for 13 pt labels. The icon orange never sits behind text |
| White on `#c2410c` | 5.18 | Passes AA. This is the button fill |
| Machine ink on canvas | 7.94 dark, 6.01 light | Passes AA |
| Machine ink on a selected row | 6.77 dark, 5.23 light | Passes AA |
| Remote on canvas (non-text fill) | 4.30 dark, 5.17 light | Passes AA |
| Subtle on dark canvas | 3.90 | Fails AA for body text. Never use it for text a person must read |

### 2.2 States

| State | Mark | ASCII | Word | Dark | Light | Source |
|---|---|---|---|---|---|---|
| Synced | none | none | none | | | `applied`, no `update`, no `error` |
| Pending | `…` | `~` | Applying | `#a1a1aa` | `#52525b` | `applied: false`, or an outbox row for this item |
| Update available | `↑` | `^` | Update | `#93baed` | `#215da5` | `SkillRow.update` |
| Drifted | `≠` | `!` | Edited outside | `#e0ae57` | `#7e4f04` | `TargetRow.drift` |
| Conflict | `◆` | `#` | Conflict | `#fb9890` | `#8e3e3a` | an entry in `conflicts` |
| Failed | `×` | `x` | Failed | `#fb9890` | `#8e3e3a` | `SkillRow.error`, outbox `state: failed` |
| Offline | `○` | `-` | Offline | `#a1a1aa` | `#52525b` | `sync.error`, `Presence.online: false` |
| Revoked | `×` | `x` | Revoked | `#fb9890` | `#8e3e3a` | `session.state`, `revoked_at` |

When several apply, show the first of: Conflict, Failed, Drifted, Pending, Update. Success green
(`#7ccd8e` / `#206b38`) appears only in a toast that confirms a finished action.

### 2.3 Type

| Role | Size and face | Used for |
|---|---|---|
| Title | 17 semibold | View title |
| Heading | 13 semibold | Section, dialog title |
| Body / Strong | 13 regular / medium | Rows, labels, buttons |
| Small | 11.5 regular, tabular digits | Counts, status, times |
| Code | 12.5 mono, line height 18 | Slugs, editor, diff |
| CodeSmall | 11.5 mono | Paths, hashes |
| PairCode | 30 mono, tracking 1 | Device code only |

Version one uses the platform faces (`ui.FACE_REGULAR` to `ui.FACE_MONO`). Bundled faces can come later
through `ui.app.FontSet.add` and `Runner.set_fonts` without changing any role.

### 2.4 Space, shape, depth, motion

| Token | Value | Blood name |
|---|---|---|
| Space | 4, 8, 12, 16, 24, 32 | `ui.tokens.SPACE_XS` to `SPACE_2XL` |
| Radius: control and row / dialog | 6 / 8 | `RADIUS_MD` / `RADIUS_LG` |
| Border | 1 | `BORDER_HAIRLINE` |
| Row / strip / control height | 36 / 44 / 28 | `ROW_H` / `STRIP_H` / `CONTROL_H` |
| Sidebar / inspector width | 176 / 336 | `SIDEBAR_W` / `INSPECTOR_W` |
| Switch, row fill | 0.25 s | `ui.motion.SNAP` |
| Drawer, dialog | 0.28 s | `ui.motion.GLIDE` |
| Row leaves or enters | 0.40 s | `ui.motion.REFLOW` |

- **Depth:** three levels only. Canvas, raised, and overlay. Only overlays cast a shadow, and the kit draws it.
- **Focus ring:** the engine paints it at 1.5 pt in the text colour. It can't be recoloured, and neutral is what we want.
  `Style.focus_for` puts it on the visible shape when the hit area is larger.
- **Reduced motion:** pass `ui.MotionPref.Reduced` through `WindowSpec.motion`. The line then changes shape without a pulse.

### 2.5 Kit widgets

| Use from `ui.kit` | Build ourselves, because the kit accent is red |
|---|---|
| `dialog`, `drawer`, `callout`, `toast_stack`, `tooltip` | Filled button: `commit_button` |
| `button(.Secondary)`, `button(.Ghost)`, `button(.Danger)` | Switch: `machine_switch`. The kit switch is also 42 pt tall |
| `field`, `select`, `radio_group`, `segments`, `menu_with` | Status text: `status` |
| `meter` (Ok, Warn, Danger), `skeleton`, `spinner`, `kbd` | Connection: `line` |
| `badge` in Neutral, Ok, Warn, Danger, Link | Not used: `badge(.Accent)`, `tabs`, `progress_bar` |

### 2.6 `ui_theme.blood`

This is the exact file that compiled and passed its tests.

```blood
/// transfuse-gui theme. Neutrals and status inks are Blood's own (`ui.Theme`, `ui.kit`), so kit
/// widgets sit flush beside ours. Transfuse adds two hues: orange means "this machine" and blue
/// means another peer.
namespace transfuse.gui

/// Non-text fill: switch track, local gutter, this-machine marker. The icon's #ea580c.
pub const MACHINE_RGB: u32 = 0xea580c
/// Fill behind white 13 pt labels. #ea580c under white is only 3.56:1; this is 5.18:1.
pub const COMMIT_RGB: u32 = 0xc2410c

pub const ROW_H: f32 = 36.0
pub const STRIP_H: f32 = 44.0
pub const SIDEBAR_W: f32 = 176.0
pub const INSPECTOR_W: f32 = 336.0
pub const CONTROL_H: f32 = 28.0

/// Built once per theme change and passed by borrow; `ui.Theme` is not `Copy`.
pub struct Skin {
    pub mode: ui.tokens.Theme
    pub base: ui.Theme
    /// Orange as ink, tuned per mode for AA on every surface.
    pub machine_ink: ui.Color
    pub machine: ui.Color
    pub remote: ui.Color
    pub commit: ui.Color
    pub on_commit: ui.Color
    pub well: ui.Color
    pub hover: ui.Color
    pub press: ui.Color
    pub selected: ui.Color
    pub hairline: ui.Color
    pub info: ui.Color
    pub ok: ui.Color
    pub warn: ui.Color
    pub danger: ui.Color
}

fn rgb(dark: bool, d: u32, l: u32) -> ui.Color { ui.Color.from_rgb(if dark { d } else { l }, 1.0) }

pub fn Skin.of(mode: ui.tokens.Theme) -> Skin {
    let dark = mode is .Dark
    let base = if dark { ui.Theme.dark() } else { ui.Theme.light() }
    Skin {
        mode, base: base.clone()
        machine_ink: rgb(dark,0xfb8a4c,0xb03c05)
        machine: ui.Color.from_rgb(MACHINE_RGB,1.0)
        remote: rgb(dark,0x3b82f6,0x2563eb)
        commit: ui.Color.from_rgb(COMMIT_RGB,1.0)
        on_commit: ui.Color.from_rgb(0xffffff,1.0)
        well: rgb(dark,0x0c0c0e,0xfafafa)
        hover: ui.Color.over_srgb(base.bg,base.text,0.04)
        press: ui.Color.over_srgb(base.bg,base.text,0.10)
        selected: ui.Color.over_srgb(base.bg,base.text,0.07)
        hairline: base.border
        info: rgb(dark,0x93baed,0x215da5)
        ok: rgb(dark,0x7ccd8e,0x206b38)
        warn: rgb(dark,0xe0ae57,0x7e4f04)
        danger: rgb(dark,0xfb9890,0x8e3e3a)
    }
}

/// Every state the product can show. The mark and the word carry it; colour only repeats it.
@derive(Copy, Eq, Show)
pub enum Status { InSync, Pending, Update, Drifted, Conflict, Failed, Offline, Revoked }

pub fn Status.mark(s: Status) -> str {
    match s {
        .InSync => ""
        .Pending => "…"
        .Update => "↑"
        .Drifted => "≠"
        .Conflict => "◆"
        .Failed => "×"
        .Offline => "○"
        .Revoked => "×"
    }
}

pub fn Status.word(s: Status) -> str {
    match s {
        .InSync => "In sync"
        .Pending => "Applying"
        .Update => "Update"
        .Drifted => "Edited outside"
        .Conflict => "Conflict"
        .Failed => "Failed"
        .Offline => "Offline"
        .Revoked => "Revoked"
    }
}

pub fn Skin.ink(k: Skin, s: Status) -> ui.Color {
    match s {
        .InSync | .Pending | .Offline => k.base.muted
        .Update => k.info
        .Drifted => k.warn
        .Conflict | .Failed | .Revoked => k.danger
    }
}

/// Type roles. Mono is for anything a person might compare or paste.
@derive(Copy, Eq)
pub enum Type { Title, Heading, Body, Strong, Small, Code, CodeSmall, PairCode }

pub fn Type.font(t: Type) -> ui.Font {
    match t {
        .Title => ui.Font.sized(17.0,ui.FACE_SEMIBOLD)
        .Heading => ui.Font.sized(13.0,ui.FACE_SEMIBOLD)
        .Body => ui.Font.sized(13.0,ui.FACE_REGULAR)
        .Strong => ui.Font.sized(13.0,ui.FACE_MEDIUM)
        .Small => ui.Font { tabular_digits: true, ..ui.Font.sized(11.5,ui.FACE_REGULAR) }
        .Code => ui.Font { line_height: 18.0, ..ui.Font.sized(12.5,ui.FACE_MONO) }
        .CodeSmall => ui.Font.sized(11.5,ui.FACE_MONO)
        .PairCode => ui.Font { letter_spacing: 1.0, ..ui.Font.sized(30.0,ui.FACE_MONO) }
    }
}

/// Leading spine style for text: role plus ink.
pub fn text_style(t: Type, ink: ui.Color) -> ui.Style {
    ui.Style { font: t.font(), color: .Some(ink), text_trim: .Cap }
}

pub fn row_style(k: Skin, selected: bool) -> ui.Style {
    ui.Style {
        bg: .Some(if selected { k.selected } else { ui.Color.clear() })
        hover_bg: .Some(if selected { k.selected } else { k.hover })
        pressed_bg: .Some(k.press)
        radius: ui.tokens.RADIUS_MD
        pad: ui.Insets.xy(ui.tokens.SPACE_SM,0.0)
    }
}

/// The one filled button a view may have. `ui.kit.button(.Primary)` is fixed to Blood red.
pub fn commit_button<Msg>(mut v: ui.View<Msg>, key: str, label: str, k: Skin, move msg: Msg) {
    let id = v.scope_id().child(key)
    let st = v.style(ui.Style {
        font: ui.Font.aligned(13.0,ui.FACE_MEDIUM,.Center)
        color: .Some(k.on_commit)
        bg: .Some(k.commit)
        hover_bg: .Some(ui.Color.over_srgb(k.commit,k.on_commit,0.06))
        pressed_bg: .Some(ui.Color.over_srgb(k.commit,ui.Color.from_rgb(0,1.0),0.14))
        radius: ui.tokens.RADIUS_MD
        pad: ui.Insets.xy(ui.tokens.SPACE_MD,0.0)
        focus_for: id
    })
    v.button_box(key,label,.Hug,.Fixed(CONTROL_H),st,move msg)
}

@derive(Copy, Eq)
pub enum SwitchTone { Local, Remote }

/// 30 x 18 switch. Local is orange; Remote (another peer) is blue. Disabled switches stay visible.
pub fn machine_switch<Msg>(mut v: ui.View<Msg>, key: str, label: str, on: bool, k: Skin, move msg: Msg, tone: SwitchTone = .Local, disabled: bool = false) {
    v.stack(key,ui.Box { w: .Fixed(30.0), h: .Fixed(18.0) }) { mut v =>
        let owner = v.scope_id().child("hit")
        let hue = match tone { .Local => k.machine, .Remote => k.remote }
        let track = v.style(ui.Style {
            corners: .Capsule
            bg: .Some(if on { hue } else { k.base.subtle.with_alpha(0.40) })
            pad: ui.Insets { left: if on { 14.0 } else { 2.0 }, top: 2.0, right: if on { 2.0 } else { 14.0 }, bottom: 2.0 }
            transition: .Curve(ui.motion.SNAP.enter)
            focus_for: owner
        })
        v.row("track",ui.Box { h: .Fill, style: track }) { mut v =>
            v.decorative()
            let thumb = v.style(ui.Style {
                corners: .Circle, bg: .Some(ui.Color.from_rgb(0xffffff,1.0)), transition: .Curve(ui.motion.SNAP.enter)
            })
            v.rect("thumb",ui.Box { w: .Fixed(14.0), h: .Fixed(14.0), style: thumb })
        }
        // The button carries the name for assistive tech; its own text would not fit, so it has no ink.
        let hit = v.style(ui.Style { color: .Some(ui.Color.clear()), bg: .Some(ui.Color.clear()) })
        if !disabled { v.button_box("hit",label,.Fill,.Fill,hit,move msg) }
        v.describe_switch(on)
    }
}

/// Mark plus word. In sync renders as nothing: a healthy row stays quiet.
pub fn status<Msg>(mut v: ui.View<Msg>, key: str, s: Status, k: Skin) {
    if s is .InSync { return }
    let st = v.style(text_style(.Small,k.ink(s)))
    v.text(key,"${s.mark()} ${s.word()}",st)
}

/// How the hub reaches this machine, from `ViewState.sync`.
@derive(Copy, Eq, Show)
pub enum Link { Live, Polling, Broken }

pub fn Link.of(transport: str, error: bool) -> Link {
    if error { return .Broken }
    if transport == "sse" { .Live } else { .Polling }
}

/// The line: hub end neutral, this machine's end orange. Solid is SSE, dashed is polling,
/// a gap is offline.
pub fn line<Msg>(mut v: ui.View<Msg>, key: str, link: Link, k: Skin) {
    let hub = k.base.subtle
    let here = k.machine
    v.canvas_static(key,ui.Size { w: 72.0, h: 12.0 }) { mut c =>
        let pt: fn(f32) -> ui.canvas.Pt = { x => ui.canvas.Pt.new(x,6.0) }
        let ink = ui.canvas.StrokeStyle { width: 2.0, ink: hub, caps: ui.CAP_ROUND }
        match link {
            .Live => c.line(pt(7.0),pt(65.0),ink)
            .Polling => for i in 0..5u64 { let x = 9.0+i.to_f32()*12.0; c.line(pt(x),pt(x+5.0),ink) }
            .Broken => { c.line(pt(7.0),pt(26.0),ink); c.line(pt(46.0),pt(65.0),ink) }
        }
        c.line(pt(3.0),pt(3.0),ui.canvas.StrokeStyle { width: 6.0, ..ink })
        c.line(pt(69.0),pt(69.0),ui.canvas.StrokeStyle { width: 6.0, ink: here, caps: ui.CAP_ROUND })
    }
    v.decorative()
}

// ---- Contrast gate ----

pub const TOK_MACHINE_INK: ui.tokens.TokColor = ui.tokens.TokColor { ix: 256 }
pub const TOK_COMMIT: ui.tokens.TokColor = ui.tokens.TokColor { ix: 257 }
pub const TOK_ON_COMMIT: ui.tokens.TokColor = ui.tokens.TokColor { ix: 258 }
pub const TOK_MACHINE: ui.tokens.TokColor = ui.tokens.TokColor { ix: 259 }
pub const TOK_REMOTE: ui.tokens.TokColor = ui.tokens.TokColor { ix: 260 }

/// Blood's neutral ramp as a `ThemeSpec`, so `ThemeDraft.bake` can check our inks against it.
pub fn spec(mode: ui.tokens.Theme) -> ui.tokens.ThemeSpec {
    if mode is .Dark {
        return ui.tokens.ThemeSpec {
            tones: [0x0c0c0e,0x111113,0x18181b,0x18181b,0x212123]
            inks: [0xf4f4f5,0xa1a1aa,0x71717a,0xfb8a4c,0x93baed,0x7ccd8e,0xe0ae57,0xfb9890]
            is_dark: true, border_rgb: 0x27272a, border_alpha: 1.0, focus_rgb: 0xf4f4f5
        }
    }
    ui.tokens.ThemeSpec {
        tones: [0xfafafa,0xffffff,0xf4f4f5,0xf4f4f5,0xefefef]
        inks: [0x18181b,0x52525b,0x71717a,0xb03c05,0x215da5,0x206b38,0x7e4f04,0x8e3e3a]
        is_dark: false, border_rgb: 0xe4e4e7, border_alpha: 1.0, focus_rgb: 0x18181b
    }
}

pub fn bake(mode: ui.tokens.Theme) -> ui.tokens.ThemeTable fails { ui.tokens.ThemeError } {
    let s = spec(mode)
    let d = ui.tokens.ThemeDraft.from_spec(ui.tokens.ThemeKey.from_theme(mode),s)
    let _ = d.set_color_rgb(TOK_MACHINE_INK,s.ink_rgb(.Accent))
    let _ = d.set_color_rgb(TOK_COMMIT,COMMIT_RGB)
    let _ = d.set_color_rgb(TOK_ON_COMMIT,0xffffff)
    let _ = d.set_color_rgb(TOK_MACHINE,MACHINE_RGB)
    let _ = d.set_color_rgb(TOK_REMOTE,if mode is .Dark { 0x3b82f6 } else { 0x2563eb })
    let ns = [ui.tokens.TokNs { name: "transfuse", color_base: 256, color_len: 5, dim_base: 64, dim_len: 0 }]
    let checks = [
        ui.tokens.ContrastCheck.aa(TOK_MACHINE_INK,ui.tokens.TOK_SURFACE_BASE,.Canvas),
        ui.tokens.ContrastCheck.aa(TOK_MACHINE_INK,ui.tokens.TOK_SURFACE_RAISED,.Canvas),
        ui.tokens.ContrastCheck.aa(TOK_MACHINE_INK,ui.tokens.TOK_SURFACE_SELECTED,.Canvas),
        ui.tokens.ContrastCheck.aa(TOK_ON_COMMIT,TOK_COMMIT,.Canvas),
        ui.tokens.ContrastCheck.aa_large(TOK_MACHINE,ui.tokens.TOK_SURFACE_BASE,.Canvas),
        ui.tokens.ContrastCheck.aa_large(TOK_REMOTE,ui.tokens.TOK_SURFACE_BASE,.Canvas),
        ui.tokens.ContrastCheck.aa(ui.tokens.TOK_INK_QUIET,ui.tokens.TOK_SURFACE_SELECTED,.Canvas),
        ui.tokens.ContrastCheck.aa(ui.tokens.TOK_INK_LINK,ui.tokens.TOK_SURFACE_SELECTED,.Canvas),
        ui.tokens.ContrastCheck.aa(ui.tokens.TOK_INK_WARN,ui.tokens.TOK_SURFACE_SELECTED,.Canvas),
        ui.tokens.ContrastCheck.aa(ui.tokens.TOK_INK_DANGER,ui.tokens.TOK_SURFACE_SELECTED,.Canvas),
    ]
    d.bake(ns,checks)?
}
```

One `lint_layout` finding is expected. The switch's accessible name lives in a button that is narrower
than the name, so it is drawn without ink. `describe_switch` only works on a `Button`, and a `Button`
always owns its label. Remote switches use `Skin.remote` and the contrast gate checks it in both themes.

---

## 3. Window and shell

### 3.1 Window

| Property | Value |
|---|---|
| Default / minimum size | 1120×720 / 880×560 |
| Kind | `WindowKind.Standard`, `toolbar: .None` on Linux and Windows, `.Unified { sidebar_w: SIDEBAR_W }` on macOS |
| Close | `ui.app.ClosePolicy.Close`. The daemon keeps syncing without the window |
| Entry | `Runner.open` and `Runner.next`. `ui.app.run` is a dark-only single window |

Keep a width class in state and update it from `Shell.on_change`. Reading `v.width()` rebuilds on every resize step.

| Class | Width | Change |
|---|---|---|
| Wide | 1040 and up | Inspector is a column |
| Regular | 880 to 1039 | Inspector is a `ui.kit.drawer` over the list |

### 3.2 Frame

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ desk  ●━━━━━● sync.example.com  Live                                       Search  Ctrl+K    [Sync now] │
├─────────────────┬───────────────────────────────────────────────────────┬────────────────────────────────┤
│                 │                                                       │                                │
│▐ Skills      18 │                                                       │                                │
│  AGENTS.md      │                              view                     │           inspector            │
│  Machines 1 new │                                                       │                                │
│  Sync       2 ◆ │                                                       │                                │
│                 │                                                       │                                │
│                 │                                                       │                                │
│                 │                                                       │                                │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Strip, left to right:** machine name in orange, line, hub host, transport word, search, `Sync now`.
  The full hub URL is in the tooltip. While a sync runs, the button reads `Syncing` with a 12 pt `ui.kit.spinner`.
- **Sidebar counts:** Skills shows a neutral total. Machines shows pending approvals and Sync shows conflicts plus
  failed changes, both in the state ink with their word. Zero shows nothing.
- **Pending approval on any view:** a one-line banner under the strip, `prod-vps-1 wants to join. K7M4-9P2X  [Review]`.
  Linux has no `ui.desktop.notify`, so the banner is the only prompt there.
- **Every peer is equal:** every active machine sees the full machine list, the conflict list, and all management
  actions. There are no roles.

```
shell  (col)
├─ strip        row, 44 pt: name · line · host · word · space · search · Sync now
├─ banner       0 or 1 row, 36 pt: approval > drift > update error
└─ body         row
   ├─ sidebar   col, 176 pt, raised: 4 nav rows
   ├─ view      col, fill
   └─ inspector col, 336 pt, raised (Wide), or ui.kit.drawer (Regular)
overlay         ui.kit.dialog · search · ui.kit.toast_stack
```

### 3.3 Search

`Ctrl+K` opens a 560 pt panel at the top of the window. It lists skills, agents, machines and
commands in one ranked list. `fuzzy.Matcher.new(.Smart)` ranks, and `match_indices` returns the letters to
set in semibold. `Enter` opens the item. On a skill, `Ctrl+Enter` flips its switch without leaving the panel.

### 3.4 Keyboard

| Keys | Action | | Keys | Action |
|---|---|---|---|---|
| `Ctrl+1` to `Ctrl+4` | Switch view | | `Space` | Flip the selected skill |
| `Ctrl+K` | Search everything | | `Enter` | Open the inspector |
| `Ctrl+F` or `/` | Filter this list | | `Ctrl+N` | Add skill, or create invite |
| `Ctrl+R` | Sync now | | `Ctrl+S` | Save the editor |
| `↑ ↓` or `j k` | Move selection | | `Esc` | Close overlay, then clear filter |

`v.key` matches modifiers exactly, and Ctrl arrives as `cmd` on Linux and Windows, so one binding covers all
three systems. Single letters bind with `v.on_key` on the list, never on the window, so they can't fire while someone types.
A list is one tab stop and arrows move inside it. A dialog focuses its first field, or its safe button when it has no field.

### 3.5 States of the whole window

The window paints its frame first and never waits for the daemon.

| State | Detect | Screen |
|---|---|---|
| Starting | Socket connects, no snapshot yet | Frame with `ui.kit.skeleton` rows after 150 ms |
| Daemon missing | Connect fails for 2 s | "The sync service isn't running." `[Start it]`, and the log path below. Start it through `std.sys.Process` |
| Signed out | `session.state: signed_out` | Onboarding (§3.6) |
| Offline | `sync.error` set | Everything stays usable. The line breaks and the word reads `Offline, 3 waiting` |
| Changes waiting | `outbox` not empty | Those rows show `… Applying`. Sync lists them |
| Revoked | `session.state: revoked` | Full view: "This machine was removed from sync.example.com. Skills already here still work." `[Sign in again]` |
| Version mismatch | `view.subscribe` rejects the version | "The app and the sync service are different versions." `[Restart the service]` |

**Data flow.** One `ViewState` replaces the last on every `view.changed`. The client keeps only what the daemon
doesn't know: selection, filter, drafts, open overlay. A flipped switch moves at once and stays marked pending until
`operation.finished` for its `op_id`. On `error` it moves back and a toast gives the reason.

On Linux and macOS the daemon socket goes straight into `Shell.fd`, with no worker thread. `Shell.fd` isn't supported on
Windows, so there `Shell.every` polls the pipe without blocking.

### 3.6 Sign in

```
┌────────────────────────────────────────────────────────────────────────┐
│                                                                        │
│ Connect this machine                        sync.example.com  [Change] │
│                                                                        │
│      [ Approve on another machine | Use a code ]                       │
│                                                                        │
│                                                                        │
│                        K7M4-9P2X                                       │
│                                                                        │
│      Open transfuse on another enrolled machine and check that        │
│      it shows this code. Or run there:                                 │
│                                                                        │
│      transfuse machines approve K7M4-9P2X                [Copy]        │
│                                                                        │
│      ◌ Waiting for approval            4:12 left   [New code]          │
│                                                                        │
└────────────────────────────────────────────────────────────────────────┘
```

1. **Connect.** One field for the hub address, and `Continue`. The hub must use HTTPS or a loopback address. Check that before the call.
2. **Approve** (default). `login.start` returns the code. The time left is `expires_at - now`, updated every second by `Shell.every`.
   `login.progress` drives the end states below.
3. **Use a code.** `login.redeem` accepts `INV-…` or `BOOT-…`. The first machine on a new hub needs the `BOOT-…` code from the hub's log, and the tab says so. That code lasts 15 minutes. After that, `transfuse serve invite` on the hub makes a new one.

| Result | Screen |
|---|---|
| `ready` | Straight to Skills. The toast reads "This machine is connected as desk." |
| `denied` | "The request was denied on another machine." `[Ask again]` |
| `expired` | The code dims. "This code expired." `[Get a new code]` |
| Hub unreachable | Under the address field: "No answer from sync.example.com." |
| Outbox not empty | "3 changes haven't reached the old hub." `[Send them]` `[Discard them]`. The daemon refuses the login until then |

---

## 4. Views

### 4.1 Skills

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ desk  ●━━━━━● sync.example.com  Live                                       Search  Ctrl+K    [Sync now] │
├─────────────────┬───────────────────────────────────────────────────────┬────────────────────────────────┤
│                 │                                                       │                                │
│▐ Skills      18 │ Skills                      [Add skill]  [Update all] │ code-review               (━●) │
│  AGENTS.md      │                                                       │                                │
│  Machines 1 new │ Filter…                                               │ 3f9c2e1 → 8d02b7c              │
│  Sync       2 ◆ │ All 18  Enabled 14  Disabled 4  Updates 2  More       │ [Update]  Updates every machine│
│                 │───────────────────────────────────────────────────────│                                │
│                 │ 2 skills here aren't synced: pdf-tools…      [Review] │ Source                         │
│                 │───────────────────────────────────────────────────────│ vercel-labs/agent-skills       │
│                 │ On desk                                               │ skills/code-review             │
│                 │▐(━●) code-review     vercel-labs/age…  3/4   ↑ Update  │ Follows main                   │
│                 │ (━●) codebase-design mattpocock/skil…  2/4             │ sha256:9f2b61c04d7e · r4       │
│                 │ (━●) deploy-notes    Custom             1/4  ◆ Conflict │                                │
│                 │ (● ) docx            anthropics/skil…  0/4             │ Enabled on machines            │
│                 │ (━●) frontend-design anthro…           3/4  ↑ Update  │ desk · This machine      (━●)  │
│                 │ (━●) plannotator     plugin · market   2/4  … Applying │ laptop                   (━●)  │
│                 │ (━●) writing-for-ag… mattpocock/skil…  1/4  × Failed  │ build-1                  (● )  │
│                 │                                                       │                [All]   [None]   │
│                 │                                                       │ On disk                        │
│                 │                                                       │ ~/.agents/skills/code-review   │
│                 │                                                       │ ~/.claude/skills/code-review   │
│                 │                                                       │ ~/.gemini/config/skills/code-… │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

**A list, not a grid.** Slugs are the thing people scan for. Cards break the switch column into a zigzag,
show about a third as many skills and make arrow keys ambiguous.

**Row, left to right:** switch, slug (Code), source (Small, muted, cut in the middle), fleet count pill (Small, muted),
version (CodeSmall), status. Clicking the row selects it. Clicking the switch only flips it.

**Switch scope.** Main-list switches are always this machine, in orange. The fleet count pill (`3/4`) shows how many
active peers have the skill enabled. The inspector's **"Enabled on machines"** section lists every active machine:
this machine gets an orange `.Local` switch (`desk · This machine`), remote peers get blue `.Remote` switches with
online/last-seen status, disabled while this machine is offline. `All`/`None` toggle the skill across machines.
Remote switches are live-only: if a remote peer is offline, the hub still records the change and it applies when that
peer reconnects. Toggling a remote peer while this machine is offline shows an offline notice instead of queuing.

**Source badges** are plain muted text, since a filled chip per row would outweigh the slug:

| `source_kind` | Text |
|---|---|
| `vercel-skills`, `git` | `owner/repo`, or the full URL for other hosts |
| `claude-plugin` | `plugin · marketplace` |
| `custom` | `Custom` |

**Filters:** `All`, `Enabled`, `Disabled`, `Updates`, `Upstream`, `Custom`, `Claude plugins`. One can be active. A
filter with no matches is hidden, except `All`. The text filter combines with it.

**Updates.** `Update` in a row sends that skill. When two or more are waiting the header offers `Update all`, the view's filled
button. An update is published to the hub, so the inspector says "Updates every machine" beside the button.

**Found on this machine.** When `discoveries` has entries, one row sits above the list: "2 skills here aren't synced: pdf-tools, triage"
with `[Review]`. It opens a dialog with one line per skill: slug, path, detected source, `[Sync it]`, `[Ignore]`. These call `skills.adopt` and
`skills.dismiss` with the row's fingerprint. A `409` means the folder changed, so reload that line.

**Inspector:** switch, update with old and new version, source, path in the repo, what it follows, bundle hash, revision,
then **"Enabled on machines"** with an `All`/`None` row and one switch per active machine, then "On disk" with one line
per agent from `skills.get.placements`. A failed placement shows its error under the path. Hashes and paths copy on click.

**Add a skill.** The dialog resolves first and adds second, so nobody installs an unseen folder.

```
┌────────────────────────────────────────────────────────────┐
│                                                            │
│ Add a skill                                                │
│                                                            │
│ [anthropics/skills@main        ]                    [Find] │
│                                                            │
│ 19be7aa · 3 skills                                         │
│                                                            │
│ [x] docx              skills/docx                          │
│ [x] xlsx              skills/xlsx                          │
│ [ ] pptx              skills/pptx                          │
│                                                            │
│                                   [Cancel]  [Add 2 skills] │
│                                                            │
└────────────────────────────────────────────────────────────┘
```

| Step | Call | Notes |
|---|---|---|
| Type | none | Accepts `owner/repo`, `owner/repo@ref` or a git URL |
| Find | `skills.inspect` | Shows the commit and every candidate. The dialog stays open on error, with the text kept |
| Add | `skills.add` per checked skill | Each uses the inspected `commit`, so what was shown is what arrives |

| State | Screen |
|---|---|
| No skills | "No skills yet." `[Add a skill]`, plus the found row if there are any |
| No match | "Nothing matches “dockr”." `[Clear filter]` |
| Row error | `× Failed` in the row. The full error is in the inspector, with `[Try again]` |

### 4.2 AGENTS.md

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ desk  ●━━━━━● sync.example.com  Live                                       Search  Ctrl+K    [Sync now] │
├─────────────────┬────────────────────────────────────────────────────────────────────────────────────────┤
│                 │                                                                                        │
│  Skills      18 │ Base                 r14 · every machine │ Result              [Claude Code ▾]  9.8 KB │
│▐ AGENTS.md      │──────────────────────────────────────────│─────────────────────────────────────────────│
│  Machines 1 new │  ## Commits                              │    ## Commits                               │
│  Sync       2 ◆ │                                          │                                             │
│                 │  One change per commit. Say why          │                                             │
│                 │  in the body, not what.                  │    One change per commit. Say why           │
│                 │                                          │    in the body, not what.                   │
│                 │ [Edit]                             Saved │                                             │
│                 │──────────────────────────────────────────│  ▌ # This machine                           │
│                 │ Local                      stays on desk │  ▌                                          │
│                 │ ▌ # This machine                         │  ▌ Containers run under podman,             │
│                 │ ▌                                        │  ▌ not docker.                              │
│                 │ ▌ Containers run under podman,           │                                             │
│                 │ ▌ not docker.                            │                                             │
│                 │ [Edit]                  Unsaved   [Save] │                                             │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

The left pane holds what you write. The right pane is the file the agent reads.

- **Base** goes to every machine and is editable by any peer. There is no read-only mode.
- **Local** stays here. An orange rule runs down its left edge.
- **Result** comes from `agents.preview`, showing pure Markdown with no managed-comment header. The same orange rule marks
  the lines that came from Local, so the source of each line is visible in the output. Cursor's `.mdc` frontmatter lines
  are subtle; other targets have no header lines. When either Base or Local is empty there is no extra separator blank line.

**Preview timing.** Call `agents.preview` 150 ms after the last change with a rising `generation`, and drop any reply with an older one.
Keep the last good text on screen meanwhile.

**Agent picker:** `ui.kit.select` with Claude Code, Codex CLI, OpenCode, Cursor, Antigravity, Gemini CLI and GitHub Copilot. An agent that isn't
installed is listed as `not found` and can still be previewed. Each entry carries its own drift mark.

**Size.** With a `max_bytes`, `ui.kit.meter` shows `9.8 of 32 KB` (Codex: 32,768 bytes, Antigravity: 24,000 bytes). It warns at 80 % and turns to
danger at 100 %. Over the limit it reads "1.2 KB over. Codex will cut the end, which is Local." Other agents show the size alone.

**Override file.** When `shadow` is set: "Codex is reading `~/.codex/AGENTS.override.md` instead of this file." `[Show the file]`.

**Saving.** `Ctrl+S` saves the focused pane. `agents.saveBase` sends `base_rev` and `agents.saveLocal` sends `local_hash`. If the base moved
meanwhile, keep the draft and show "laptop saved a newer Base." `[Compare]`. Each pane shows `Unsaved` while its text differs, and closing the
window with a draft asks first.

**Edited outside.** Shown above the result for the agent in question, and as a mark on the sidebar entry:

```
┌────────────────────────────────────────────────────────────────────────────────────────┐
│ ≠ CLAUDE.md was edited outside transfuse. Updates to it are paused.                    │
│   Your version is saved at ~/.config/transfuse/backups/claude-7c1e                     │
│   [Move 3 lines to Local]  [View diff]  [Replace the file]                             │
└────────────────────────────────────────────────────────────────────────────────────────┘
```

| Button | Brief's name | Call |
|---|---|---|
| Move 3 lines to Local | Import diff into Local Append | `agents.recover`, `choice: import` |
| View diff | View Diff | `agents.diff`, unified, in a drawer |
| Replace the file | Regenerate | `agents.recover`, `choice: regenerate`. The backup path is in the banner, so there is no second prompt |

Import only adds lines. When the outside edit also removed lines, add: "2 removed lines will come back."

**Editor limit in 0.0.23.** `v.editor` with `ui.SharedDocument` draws a multi-line editor, but desktop key input reaches single-line fields
only. A test confirms it: after focus, `Commit` and `Key` events leave the document at revision 0. Ship in two steps:

- **3a.** Both panes are readable, and `Edit` opens the text in `$VISUAL` or the system editor. The view reloads when the file is saved.
- **3b.** An inline editor that turns `v.on_input` events into `ui.doc.Edit` values and applies them with `Scene.edit_document`. Wayland input
  methods don't work in 0.0.23, so keep the external editor as a permanent second way in.

### 4.3 Machines

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ desk  ●━━━━━● sync.example.com  Live                                       Search  Ctrl+K    [Sync now] │
├─────────────────┬─────────────────────────────────────────────────────┬──────────────────────────────────┤
│                 │                                                     │ Machine Inspector                │
│  Skills      18 │ Machines                             [Create invite] │ laptop                           │
│  AGENTS.md      │                                                     │ macos arm64 · Online             │
│▐ Machines 1 new │ prod-vps-1 wants to join                 4:12 left │                                  │
│  Sync       2 ◆ │    K7M4-9P2X        linux x86_64                     │ All                        None │
│                 │ Check that prod-vps-1 shows the same code.          │                                  │
│                 │                            [Deny]  [Approve]        │ (━●) code-review          4/6    │
│                 │─────────────────────────────────────────────────────│ (━●) codebase-design             │
│                 │ Machine                 System          Skills Seen │ (● ) docx                        │
│                 │ desk · This machine     linux x86_64    4/6    Onl… │ (━●) frontend-design             │
│                 │▍laptop                  macos arm64     4/6    Onl… │ (━●) plannotator                 │
│                 │ build-1                 linux x86_64    2/6    Onl… │ (● ) tdd                         │
│                 │ win-pc                  windows x86_64  3/6    3 h…  │ (● ) xlsx                        │
│                 │─────────────────────────────────────────────────────│                                  │
│                 │ old-laptop              linux x86_64    Removed 12 Dec│                                │
│                 │                                                     │ [Revoke laptop…]                 │
└─────────────────┴─────────────────────────────────────────────────────┴──────────────────────────────────┘
```

**Approving.** The code is the largest text in the view, because comparing it is the whole task. `Approve` is the view's filled
button and `Deny` is quiet. A stack of requests shows one at a time, oldest first, with `1 of 3`. When `expires_at` passes,
the card leaves the list. A `410` reads "This request expired. Ask prod-vps-1 to try again." Sign-in copy names
`transfuse machines approve <code>` and `transfuse serve invite`.

| Column | From `Presence` |
|---|---|
| Machine | `name`, orange with "This machine" for `session.machine_id`; rows are selectable |
| System | `os`, `arch` |
| Skills | enabled/total skills on that machine (`4/6 skills`), from `Connection.machine_skill_count` |
| Seen | `Online`, or `last_seen` as relative time |
| Behind | `sync.seq - last_seq`. Empty when 0 |

**Machine Inspector.** Selecting an active machine row opens a right-hand inspector (Wide) or `ui.kit.drawer` (Regular,
`s.panel == "machine_inspector"`). It shows the machine name, OS/arch, online status (and
`"Offline — changes apply when <name> reconnects"` when that peer is offline), `All`/`None` actions, and every skill
with a switch. Switches for this machine are orange `.Local`; switches for a remote peer are blue `.Remote` and are
disabled while this machine is offline. Changes to a remote peer are live-only.

**Revoke** is in the row's menu and in the inspector, not in the row. The dialog says what happens: "Remove win-pc? It stops syncing at once. Files already on it stay."
`[Cancel]` `[Remove win-pc]`. Cancel has the focus. Revoked machines drop below a divider. `Revoke` is hidden or disabled
for this machine and for the last active machine; the hub also rejects both.

**Invite:** the way in for a server without a screen.

```
┌────────────────────────────────────────────────────────────┐
│                                                            │
│ Invite a machine                                           │
│                                                            │
│                           Lasts  [10 minutes ▾]            │
│                                                            │
│ Run this on the new machine:                               │
│ ┌──────────────────────────────────────────────────────┐   │
│ │ transfuse login https://sync.example.com             │   │
│ │   --code INV-9f2b61c0…7e41 --name prod-vps-1         │   │
│ └──────────────────────────────────────────────────────┘   │
│ Works once, for 9:41. Not shown again after you close.     │
│                                                            │
│                                    [Close]  [Copy command] │
│                                                            │
└────────────────────────────────────────────────────────────┘
```

Lifetimes: 10 minutes (default), 1 hour, 24 hours (the hub's maximum). Pick the lifetime first; `Create` makes the code. The
code is long, so the box cuts it in the middle and `Copy command` copies all of it. It works once, and it can't be shown
again after the dialog closes. Copy goes through `ui.Window.clipboard_write`, reached with `Runner.with_window`
after `Runner.next`. The button then reads `Copied` for two seconds.

### 4.4 Sync

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ desk  ●━━━━━● sync.example.com  Live                                       Search  Ctrl+K    [Sync now] │
├─────────────────┬────────────────────────────────────────────────────────────────────────────────────────┤
│                 │                                                                                        │
│  Skills      18 │ Sync                                                                                   │
│  AGENTS.md      │                                                                                        │
│  Machines 1 new │ ●━━━━━● Live · last contact 4 s ago · change 4127            Service running, pid 2214 │
│▐ Sync       2 ◆ │────────────────────────────────────────────────────────────────────────────────────────│
│                 │ Needs a decision                                                                       │
│                 │ ◆ AGENTS.md Base     laptop's edit of r13 overlaps r14                       [Resolve] │
│                 │                                                                                        │
│                 │ Waiting to send                                                          [Discard all] │
│                 │ … tdd                turn on                                                    queued │
│                 │ × team-notes         publish · hub answered 409                                [Retry] │
│                 │                                                                                        │
│                 │ Recent changes                                                                         │
│                 │   2 min ago    laptop     team-notes    r11                                            │
│                 │   1 h ago      desk       AGENTS.md     r14                                            │
│                 │   yesterday    laptop     docx          r3                                             │
│                 │                                                                                        │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

- **Connection:** transport, last contact, sequence, service pid from `daemon.status`. An error shows its text here in full.
- **Waiting to send:** one row per outbox entry. A failed row shows its error and `[Retry]`. Until RPC 4 exists,
  leave `[Retry]` out: `Sync now` sends the queue again. `Discard all` asks first, naming the count.
- **Recent changes:** the `changes` feed, newest first. A row opens the skill or the file.

**Resolving a conflict** takes over the view, with `Back to Sync` at the top left.

```
┌──────────────────────────────────────────────────────────────────────────────────────────────────────────┐
│ ‹ Back to Sync      AGENTS.md Base                                       Part 1 of 2   [Previous] [Next] │
├─────────────────────────────┬─────────────────────────────┬──────────────────────────────────────────────┤
│ laptop's edit         ours  │ Before both            r13  │ Hub now                 theirs · r14         │
│                             │                             │                                              │
│ Run the full test suite     │ Run the tests before you    │ Run the tests for the files you              │
│ before you finish.          │ finish.                     │ changed.                                     │
│ Paste the failing output,   │                             │                                              │
│ not a summary.              │                             │                                              │
│                             │                             │                                              │
│     [Use laptop's edit]     │                             │              [Keep hub version]              │
├─────────────────────────────┴─────────────────────────────┴──────────────────────────────────────────────┤
│ Result                                                                                     [Edit result] │
│    12  ## Before you finish                                                                              │
│    13                                                                                                    │
│  ? 14  Part 1 is open                                                                                    │
│    15                                                                                                    │
│    16  Leave unrelated files alone.                                                                      │
├──────────────────────────────────────────────────────────────────────────────────────────────────────────┤
│ [Drop laptop's edit]                                                       1 of 2 parts decided   [Save] │
└──────────────────────────────────────────────────────────────────────────────────────────────────────────┘
```

**Names.** In transfuse, `ours` is the incoming edit and may come from another machine. A button that says "Keep Ours" would be wrong half the time.
Buttons name the origin, and the CLI's word follows in small mono:

| Button | Brief's name | Effect |
|---|---|---|
| Use laptop's edit | Keep Ours | This part takes `ours` |
| Keep hub version | Take Theirs | This part takes `theirs` |
| Edit result | Edit Merged | Opens this part for editing |
| Drop laptop's edit | Abandon | `conflicts.abandon`, after a prompt |

**Parts.** `conflicts.get` returns a draft with Diff3 markers. Split it at the markers. Each region is one part, and `Alt+↑` and `Alt+↓`
move between them. Lines that differ are tinted, and changed words are semibold. Part choices are local until `Save`.

| Choices | Call |
|---|---|
| All choices, including picks from one side | `conflicts.resolve` with `choice: edit` and the assembled `content`, including all clean changes |

`Save` stays disabled until no part is open. If `head_rev` moved, keep the choices, reload, and mark only the parts that changed.

**Skill bundles** list conflicting files on the left and use `conflicts.file` for each. A binary file has no diff, so it shows both hashes and the
two pick buttons.

---

## 5. Terminal

The mockups below are rendered output, not drawings.

### 5.1 Budget

| Rows at 80×24 | Content |
|---|---|
| 1 | Header: name, this machine, line |
| 2 | Tabs |
| 3 | Rule |
| 4 to 22 | Body, 19 rows |
| 23 | Message, scroll position |
| 24 | Keys |

At 120 columns and up, detail moves from the bottom to a 41-column right pane, and conflicts show three versions side by side.
Below 80×24, drop the source column, then the detail strip. Below 60×16 show only "Make the window larger (60×16)."

Skill columns: bar 1, switch 4, slug 27, source 24, gap 2, version 9, status 11. They need 78 cells, so nothing moves when a status appears.

### 5.2 Skills

80×24:

```
 transfuse  desk                                       hub ●━━━━━━● here   live
 [1] Skills 18   [2] AGENTS.md   [3] Machines 1 waiting   [4] Conflicts 1
────────────────────────────────────────────────────────────────────────────────
 / filter                  All 18  On 14  Off 4  Updates 2  Custom 2  Plugins 2
 + 2 skills on this machine are not synced: pdf-tools, triage          i review
▍[x] code-review                vercel-labs/agent-skills  3f9c2e1  ↑ Update
 [x] codebase-design            mattpocock/skills         a81d004
 [x] deploy-notes               custom                    r6       ◆ Conflict
 [x] diagnosing-bugs            mattpocock/skills         a81d004
 [ ] docx                       anthropics/skills         19be7aa
 [x] frontend-design            anthropics/skills         19be7aa  ↑ Update
 [x] team-notes                 custom                    r11
 [x] plannotator@market         claude-plugin             1.4.2    … Applying
 [ ] resolving-merge-conflicts  https://git.…t-tools.git  77c01fe
 [x] tdd                        mattpocock/skills         a81d004
 [x] writing-for-agents         mattpocock/skills         a81d004  × Failed
 [x] xlsx                       anthropics/skills         19be7aa
────────────────────────────────────────────────────────────────────────────────
 code-review 3/4 machines                                 on for this machine
 Update    3f9c2e1 to 8d02b7c   u updates every machine
 Source    vercel-labs/agent-skills@main  skills/code-review
 Agents    Claude Code link, Codex CLI, OpenC…e, Cursor, Copilot read canonical
 Turned on tdd.                                                   1 to 12 of 18
 Space on/off  m machines  / filter  u update  r sync  ? keys  q quit
```

120×36:

```
 transfuse  desk                                                                               hub ●━━━━━━● here   live
 [1] Skills 18   [2] AGENTS.md   [3] Machines 1 waiting   [4] Conflicts 1
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 / filter                                                          All 18  On 14  Off 4  Updates 2  Custom 2  Plugins 2
 + 2 skills on this machine are not synced: pdf-tools, triage                                                  i review
▍[x] code-review                vercel-labs/agent-skills  3f9c2e1  ↑ Update   │ code-review         on for this machine
 [x] codebase-design            mattpocock/skills         a81d004             │ Fleet     3/4 machines
 [x] deploy-notes               custom                    r6       ◆ Conflict │ Update    3f9c2e1 to 8d02b7c
 [x] diagnosing-bugs            mattpocock/skills         a81d004             │ Source    vercel-labs/agent-skills
 [ ] docx                       anthropics/skills         19be7aa             │ Path      skills/code-review
 [x] frontend-design            anthropics/skills         19be7aa  ↑ Update   │ Follows   main
 [x] team-notes                 custom                    r11                 │ Bundle    sha256:9f2b61c04d7e
 [x] plannotator@market         claude-plugin             1.4.2    … Applying │ Revision  r4
 [ ] resolving-merge-conflicts  https://git.…t-tools.git  77c01fe             │
 [x] tdd                        mattpocock/skills         a81d004             │ Placed on disk
 [x] writing-for-agents         mattpocock/skills         a81d004  × Failed   │ ~/.agents/skills/code-review
 [x] xlsx                       anthropics/skills         19be7aa             │ ~/.claude/skills/code-review (link)
 [x] yaml-lint                  mattpocock/skills         a81d004             │ ~/.gemini/config/skills/code-review
 [ ] zed-tasks                  anthropics/skills         19be7aa             │
 [x] zig-style                  mattpocock/skills         a81d004             │
 [x] zod-schemas@market         claude-plugin             0.9.0               │
 [x] zoom-notes                 mattpocock/skills         a81d004             │
 [ ] zsh-tips                   mattpocock/skills         a81d004             │
                                                                              │
                                                                              │
                                                                              │
                                                                              │
                                                                              │
                                                                              │
                                                                              │
                                                                              │
                                                                              │
                                                                              │
                                                                              │
 Turned on tdd.
 Space on/off  m machines  / filter  u update  a add  r sync  ? keys  q quit
```

`Space` flips the switch for this machine. The message row confirms it, and offline it says when the hub will know.

Press `m` on a skill to open the **skill machines** modal: it lists every active machine with `[x]`/`[ ]` checkboxes.
`Space` toggles the highlighted machine (`skills.setEnabled` with `machine_id`); local toggles queue offline-first,
remote toggles are live-only and fail cleanly when offline. The Skills inspector includes the fleet count (`3/4`).

### 5.3 AGENTS.md

The preview opens at the seam between Base and Local. `▌` marks Local lines.

```
 transfuse  desk                                       hub ●━━━━━━● here   live
 [1] Skills 18   [2] AGENTS.md   [3] Machines 1 waiting   [4] Conflicts 1
────────────────────────────────────────────────────────────────────────────────
 Base  r14, 212 lines, every machine         Local  38 lines, never leaves here
────────────────────────────────────────────────────────────────────────────────
▍ Claude Code     9.8 KB     │207   Keep public names stable.
  Codex CLI       9.8/32 KB  │208
  OpenCode        9.8 KB     │209   ## Commits
  Cursor          9.8 KB     │210
  Antigravity     9.8/24 KB  │211   One change per commit. Say why
  Gemini CLI      not found  │212   in the body, not what.
  GitHub Copilot  9.8 KB     │213
                             │214 ▌ # This machine
                             │215 ▌
                             │216 ▌ Containers run under podman, not docker.
                             │217 ▌ sudo asks for a password: write a script a…
                             │218 ▌
                             │219 ▌ ## Ports
                             │220 ▌
                             │221 ▌ 3000 to 3010 are free. Everything else is
                             │222 ▌ taken by the local registry.
                             │223 ▌

 j/k agent  b edit base  e edit local  w wrap  r sync  ? keys  q quit
```

Edited outside:

```
 transfuse  desk                                       hub ●━━━━━━● here   live
 [1] Skills 18  [2] AGENTS.md 1 edited  [3] Machines 1 waiting  [4] Conflicts 1
────────────────────────────────────────────────────────────────────────────────
 Base  r14, 212 lines, every machine         Local  38 lines, never leaves here
────────────────────────────────────────────────────────────────────────────────
▍ Claude Code     ≠ edited   │ ≠ Edited outside transfuse. Updates are paused.
  Codex CLI       9.8/32 KB  │ Backup ~/.config/transfuse/backups/claude-7c1e
  OpenCode        9.8 KB     │ m move 3 lines to Local  v diff  R replace
  Cursor          9.8 KB     │──────────────────────────────────────────────────
  Antigravity     9.8/24 KB  │207   Keep public names stable.
  Gemini CLI      not found  │208
  GitHub Copilot  9.8 KB     │209   ## Commits
                             │210
                             │211   One change per commit. Say why
                             │212   in the body, not what.
                             │213
                             │214 ▌ # This machine
                             │215 ▌
                             │216 ▌ Containers run under podman, not docker.
                             │217 ▌ sudo asks for a password: write a script a…
                             │218 ▌
                             │219 ▌ ## Ports

 j/k agent  b edit base  e edit local  w wrap  r sync  ? keys  q quit
```

### 5.4 Machines

```
 transfuse  desk                                       hub ●━━━━━━● here   live
 [1] Skills 18   [2] AGENTS.md   [3] Machines 1 waiting   [4] Conflicts 1
────────────────────────────────────────────────────────────────────────────────
 A new machine wants to join                                    expires in 4:12

 K7M4-9P2X   prod-vps-1   linux x86_64

 Approve only if prod-vps-1 shows this same code.   A approve   D deny
────────────────────────────────────────────────────────────────────────────────
 Machine           System          Skills   Last seen        Synced to
 desk              linux x86_64    4/6      this machine     4127
▍laptop            macos arm64     4/6      online           4127
 build-1           linux x86_64    2/6      online           4127
 win-pc            windows x86_64  3/6      3 h ago          4102, 25 behind
 old-laptop        linux x86_64    revoked 12 Dec








 j/k move  Enter skills  A approve  D deny  n invite  X revoke  ? keys
```

Press `A` to approve the pending request; the message row asks for confirmation `y` (or `Esc`). `D` denies after `y`.
`X` revokes after `y`, naming the machine; self and the last active machine cannot be revoked. `Enter` on an active
machine opens the **machine skills** modal listing every skill with `[x]`/`[ ]`; `Space` toggles the highlighted
skill on that machine (`skills.setEnabled` with `machine_id`). All machines are peers. Remote toggles are live-only,
and an offline remote machine shows a notice instead of queuing.

### 5.5 Conflicts

80×24, polling:

```
 transfuse  desk                                    hub ●╍ ╍ ╍ ● here   polling
 [1] Skills 18   [2] AGENTS.md   [3] Machines 1 waiting   [4] Conflicts 1
────────────────────────────────────────────────────────────────────────────────
 ◆ base/AGENTS.md laptop's edit of r13 overlaps hub r14             part 1 of 2
────────────────────────────────────────────────────────────────────────────────
 laptop's edit  ours
 │ Run the full test suite before you finish.
 │ Paste the failing output, not a summary.

 Hub now  theirs, r14
 │ Run the tests for the files you changed.

 Before both  r13
 │ Run the tests before you finish.

 Result  open. Pick o or t, or write it with e.



────────────────────────────────────────────────────────────────────────────────
 Outbox    empty
 Last      4127  laptop  team-notes r11  2 min ago

 [ ] part  o use edit  t keep hub  e write  Enter save  x abandon  ? keys
```

120×36:

```
 transfuse  desk                                                                               hub ●━━━━━━● here   live
 [1] Skills 18   [2] AGENTS.md   [3] Machines 1 waiting   [4] Conflicts 1
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 ◆ base/AGENTS.md laptop's edit of r13 overlaps hub r14                                                     part 1 of 2
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 laptop's edit  ours                   │ Before  r13                           │ Hub now  theirs, r14
 │ Run the full test suite before you  │ │ Run the tests before you finish.    │ │ Run the tests for the files you
 │ finish.                             │                                       │ │ changed.
 │ Paste the failing output, not a     │                                       │
 │ summary.                            │                                       │
                                       │                                       │
                                       │                                       │
                                       │                                       │
                                       │                                       │
────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Result  open. Pick o or t, or write it with e.
 12  ## Before you finish
 13
 14  ? part 1, waiting for your choice
 15
 16  Leave unrelated files alone.










────────────────────────────────────────────────────────────────────────────────────────────────────────────────────────
 Outbox    empty
 Last      4127  laptop  team-notes r11  2 min ago

 [ ] part  o use edit  t keep hub  e write  Enter save  x abandon  ? keys
```

`o` and `t` decide the current part and move on. `Enter` saves once every part is decided. The outbox is on this tab because both answer "what hasn't arrived".

### 5.6 Sign in, help, fallbacks

```
 transfuse                                                        not signed in






                      Approve this machine on another one

                              ╭─────────────────╮
                              │    K7M4-9P2X    │
                              ╰─────────────────╯

                Open transfuse on another enrolled machine, or run there:
                transfuse machines approve K7M4-9P2X

                    Waiting for sync.example.com   4:12 left






 c copy command  i use an invite  Esc back  q quit
```

```
 transfuse  desk                                       hub ●━━━━━━● here   live
 [1] Skills 18   [2] AGENTS.md   [3] Machines 1 waiting   [4] Conflicts 1
────────────────────────────────────────────────────────────────────────────────
 / filter                  All 18  On 14  Off 4  Updates 2  Custom 2  Plugins 2
 + 2 skills on this machine are not synced: pdf-tools, triage          i review
▍[x] code-review                vercel-labs/agent-skills  3f9c2e1  ↑ Update
 [x] co╭────────────────────────────────────────────────────────────────╮
 [x] de│  Keys                                                          │lict
 [x] di│  ────────────────────────────────────────────────────────────  │
 [ ] do│  j k ↓ ↑       move                 1 2 3 4  switch tab        │
 [x] fr│  g G           first, last          Tab      next tab          │te
 [x] te│  Ctrl-d Ctrl-u half page            /        filter            │
 [x] pl│  Space         on or off here       Esc      clear, close      │ying
 [ ] re│  Enter         details, machine     r        sync now          │
 [x] td│  m             skill machines       e        open $EDITOR      │
 [x] wr│  u  U          update one, all      A  D     approve, deny     │ed
 [x] xl│  a             add a skill          q        quit              │
───────╰────────────────────────────────────────────────────────────────╯───────
 code-review 3/4 machines                                 on for this machine
 Update    3f9c2e1 to 8d02b7c   u updates every machine
 Source    vercel-labs/agent-skills@main  skills/code-review
 Agents    Claude Code link, Codex CLI, OpenC…e, Cursor, Copilot read canonical
 Turned on tdd.
 Space on/off  m machines  / filter  u update  a add  r sync  ? keys  q quit
```

ASCII, no colour, offline (`TERM=dumb` or `BLOOD_TERM_GLYPHS=ascii`):

```
 transfuse  desk                          hub o--  --o here   offline, 3 queued
 [1] Skills 18   [2] AGENTS.md   [3] Machines 1 waiting   [4] Conflicts 1
--------------------------------------------------------------------------------
 / filter                  All 18  On 14  Off 4  Updates 2  Custom 2  Plugins 2
 + 2 skills on this machine are not synced: pdf-tools, triage          i review
>[x] code-review                vercel-labs/agent-skills  3f9c2e1  ^ Update
 [x] codebase-design            mattpocock/skills         a81d004
 [x] deploy-notes               custom                    r6       # Conflict
 [x] diagnosing-bugs            mattpocock/skills         a81d004
 [ ] docx                       anthropics/skills         19be7aa
 [x] frontend-design            anthropics/skills         19be7aa  ^ Update
 [x] team-notes                 custom                    r11
 [x] plannotator@market         claude-plugin             1.4.2    ~ Applying
 [ ] resolving-merge-conflicts  https://git.…t-tools.git  77c01fe
 [x] tdd                        mattpocock/skills         a81d004
 [x] writing-for-agents         mattpocock/skills         a81d004  x Failed
 [x] xlsx                       anthropics/skills         19be7aa
--------------------------------------------------------------------------------
 code-review 3/4 machines                                 on for this machine
 Update    3f9c2e1 to 8d02b7c   u updates every machine
 Source    vercel-labs/agent-skills@main  skills/code-review
 Agents    Claude Code link, Codex CLI, OpenC…e, Cursor, Copilot read canonical
 Turned on tdd. The hub gets it when you are back online.         1 to 12 of 18
 Space on/off  m machines  / filter  u update  r sync  ? keys  q quit
```

### 5.7 Colour

| Depth | Accent | Everything else |
|---|---|---|
| Truecolor | `#fb8a4c` dark, `#b03c05` light | `tui.Theme` as is |
| 256 | 209 dark, 130 light | `tui.Theme` as is |
| 16 and mono | Bold default ink | `tui.Theme` as is |

Sixteen colours have no orange, and the nearest one, yellow, already means drift. Remote-peer switches use
`tui.Theme`'s info/link blue where available (falling back to the accent ink in 16-colour and mono modes) so they
stay distinct from the orange "this machine" markers.

**Apply it with `View.with_theme`, not `Runtime.set_theme`.** `set_theme` marks the palette as custom, and from then on the runtime ignores the
terminal's own light or dark report. Deriving from `v.theme()` on each frame keeps that.

```blood
/// Orange has no 16-colour equivalent, and yellow already means drift. Below 256 colours the
/// accent becomes bold default ink.
pub fn skin(base: tui.Theme) -> tui.Theme {
    let dark = base.mode is .Dark
    let ink = match base.depth {
        .Truecolor => tui.InkPen { foreground: tui.Color.hex(if dark { 0xfb8a4c } else { 0xb03c05 }) }
        .C256 => tui.InkPen { foreground: tui.Color.palette(if dark { 209 } else { 130 }) }
        .C16 | .Mono => tui.InkPen { attributes: ui.tokens.ATTR_BOLD }
    }
    let focus = base.text.foreground
    tui.Theme { accent: ink, border_focus: focus, ..base.clone() }
}

pub fn draw(s: App, mut v: tui.View<Msg>) {
    let themed = skin(v.theme())
    v.with_theme(themed) { v => screen(s,mut v) }
}
```

`v.divider`, `Border.Rounded` and `tui.kit.modal` fall back to `-`, `|` and `+` on their own. Text does not. Our marks need the ASCII column from §2.2,
chosen by `caps.glyphs is .Ascii`, plus `>` for the bar, `+` for the Local gutter and `o---o` for the line. No screen uses emoji. Text
from the hub always goes through `v.text_untrusted`.

### 5.8 Keys

| Keys | Action | Where |
|---|---|---|
| `j k`, `↓ ↑`, `g G`, `Ctrl-d Ctrl-u` | Move | Lists |
| `1` to `4`, `Tab` | Switch tab | Everywhere |
| `/`, `Esc` | Filter, clear | Lists |
| `Space` | Flip on this machine | Skills |
| `m` | Skill machines modal (toggle across machines) | Skills |
| `u`, `U` | Update one, all | Skills |
| `a`, `i` | Add a skill, review found skills | Skills |
| `b`, `e` | Edit Base, edit Local in `$EDITOR` | AGENTS.md |
| `m`, `v`, `R` | Move lines to Local, diff, replace | AGENTS.md, after an outside edit |
| `Enter` | Machine skills modal (toggle that machine's skills) | Machines |
| `A`, `D`, `n`, `X` | Approve, deny, invite, revoke | Machines |
| `[ ]`, `o`, `t`, `e`, `x` | Part, use edit, keep hub, write, abandon | Conflicts |
| `r`, `?`, `q` | Sync, keys, quit | Everywhere |

While a text field has the focus, only `Esc`, `Enter` and editing keys act.

### 5.9 `$EDITOR`

`pkg/tui` 0.0.23 has no public suspend call, but `tui.run` closes its terminal host before it returns. So leaving and re-entering `tui.run` is the
handoff. State survives, and each pass gets a fresh `Runtime`, as the API requires. This compiles:

```blood
namespace transfuse.term

/// What `draw` cannot do itself. `run` performs it between two terminal sessions.
pub enum Handoff { None, Edit { title: str, initial: str } }

pub struct Shell { app: App, handoff: Handoff = .None }

priv fn on_key(mut s: Shell, ev: terminal.Event) -> tui.Action {
    if tui.matches_chord(tui.chord('e',0),ev) && s.app.screen is .Agents {
        s.handoff = .Edit { title: "local", initial: "" }
        return .Quit
    }
    if tui.matches_chord(tui.chord('q',0),ev) { return .Quit }
    if tui.matches_chord(tui.chord('1',0),ev) { s.app.screen = .Skills; return .Redraw }
    if tui.matches_chord(tui.chord('2',0),ev) { s.app.screen = .Agents; return .Redraw }
    if tui.matches_chord(tui.chord('3',0),ev) { s.app.screen = .Machines; return .Redraw }
    if tui.matches_chord(tui.chord('4',0),ev) { s.app.screen = .Conflicts; return .Redraw }
    .None
}

/// `tui.run` closes its terminal host before it returns, so the editor gets a normal screen.
/// Each pass needs a fresh `Runtime`; `s` survives, so the user comes back to the same place.
pub fn run(mut s: Shell, wake: terminal.WakeChannel, inbox: std.sync.Channel<Msg>, open_editor: |str, str| -> Option<str>) -> i32
needs { std.sys.Env, terminal.HostSys, terminal.TermWakeCtlSys, std.os.Libc, std.os.ExitCleanup } {
    let config = tui.RunConfig { title: "transfuse", tick_ms: 1000 }
    loop {
        let caps = terminal.caps_from_env()
        s.app.ascii = caps.glyphs is .Ascii
        let rt = tui.Runtime.new<Msg>(80,24,.Dark,caps,config)
        let status = tui.run(mut rt,mut s,config,wake,inbox,
            { mut s, mut v => draw(s.app,mut v) },
            { mut _s, move _msg => .Redraw },
            { mut s, ev, _ => on_key(mut s,ev) })
        if status != 0 { return status }
        match s.handoff {
            .None => return 0
            .Edit { title, initial } => { let _ = open_editor(title,initial) }
        }
        s.handoff = .None
    }
}
```

`open_editor` is the CLI's existing `edit()`. It returns the new text, which goes to `agents.saveBase`, `agents.saveLocal` or `conflicts.resolve`. If the save
fails, keep the text and offer to open it again.

---

## 6. Building it

### 6.1 Shared client

Both front ends need the same things: framing, `view.subscribe`, `op_id` tracking and state priority. Put them in one `transfuse.client` namespace with
no `ui` or `tui` import. `Status`, `Link` and their words belong there too, so the GUI and the terminal can't drift apart.

### 6.2 Order

| Phase | Scope | Done when |
|---|---|---|
| 2B.1 | Client, header, Skills | Golden frames at 80×24 and 120×36 through `tui.golden_diff` |
| 2B.2 | Machines, sign in | A second machine can join from the terminal alone |
| 2B.3 | AGENTS.md, conflicts, `$EDITOR` | The handoff works in a real terminal on Linux, macOS and Windows |
| 3.1 | Shell, theme, Skills, window states | First check with real pixels on a machine with a GPU, in both themes |
| 3.2 | Machines, sign in, Sync, resolver | `ui.lint_layout` is clean at 880, 1040 and 1120 wide |
| 3.3 | Composer 3a, then 3b | |

A Linux GUI build needs Clang 19 or later, a Vulkan driver, `wgpu-native` v29, and the development packages for Wayland, XCB, xkbcommon, FreeType,
HarfBuzz and Fontconfig.

The GUI package needs these dependencies. This manifest locked and compiled:

```blood
Package {
    name: "transfuse-gui"
    toolchain: "0.0.23"
    ffi: Ffi {}
    deps: [
        Dep { name: "ui.tokens", source: .Blood }
        Dep { name: "ui", source: .Blood, allow_ffi: true, allow_callbacks: ["blood_ui_live_relayout_cb"] }
        Dep { name: "ui.app", source: .Blood, allow_ffi: true }
        Dep { name: "tui", source: .Blood, caps: [.Env], allow_ffi: true }
    ]
    grants: [Grant { via: ["tui", "terminal"], caps: [.Env], allow_ffi: true }]
}
```

### 6.3 RPC additions

The design works without these, except where noted.

| # | Change | Why |
|---|---|---|
| 1 | Make `sync.running` real. It is always `false` today | `Syncing` can otherwise show only syncs this client started |
| 2 | Add a `connecting` transport | The start value `interval` looks the same as a working fallback |
| 3 | Return each machine's switch from `skills.get` | Implemented: `ViewState.machine_toggles` supplies remote peer states and fleet counts |
| 4 | Fill `OutboxRow.attempts` and `next_retry`. Add `outbox.retry` and `outbox.clear` | Both fields are always empty. Retry has no call. Clear works only through `cli.run` |
| 5 | Return `segments` (header, Base, Local line ranges) from `agents.preview` | Until then the client counts lines to place the orange rule |
| 6 | Return merge regions from `conflicts.get` and `conflicts.file` | Until then the client parses Diff3 markers, which breaks if a file contains marker text |
| 7 | Add `bytes` to `TargetRow` | The size column in §5.3 otherwise needs one `agents.preview` per agent |
| 8 | Add `description` from `SKILL.md` to `SkillRow` | Lets search match what a skill does, not only its slug |

### 6.4 Optimization to consider

**Problem.** `serve_clients` in `src/daemon/server.blood` builds and hashes a full `view_state` every second, even with no client connected. Each pass
re-reads and hashes every agent's instruction file.
**Change.** Skip the pass with no subscribers, and otherwise rebuild on a database change or a `pkg/watch` event.
**Effect.** An idle daemon does no periodic disk reads or hashing for the view. I read this in the source and did not measure it.

### 6.5 Platform limits in 0.0.23

| Limit | Handling |
|---|---|
| Linux: every `ui.desktop` call returns `Unsupported` | Open links with `xdg-open` through `std.sys.Process`. Approvals use the banner |
| Windows: no notifications | Same banner |
| Linux: no screen reader support | The terminal version is the accessible path. Names and switch states are still declared for macOS and Windows |
| No right-click on desktop | Every menu has a visible `…` button with the word "More" |
| Kit accent is fixed | §2.5 |
