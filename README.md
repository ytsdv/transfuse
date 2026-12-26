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
