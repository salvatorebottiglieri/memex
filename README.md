# memex

A personal wiki / second brain.

**Goal:** ingest the links I dump into my own WhatsApp chat (videos, articles, blog posts I never have time to read), pre-compute and structure their knowledge, and make it easy to consult later — with rigorous source citation and knowledge organized both by **category** and by **level of abstraction**, so an agent can navigate it efficiently.

Inspired by Andrej Karpathy's personal-wiki approach and by `iusztinpaul/ai-research-os-workshop`. Obsidian is a view-only window onto the knowledge, not the engine.

## CLI

memex exposes a JSON-only CLI (one command per operation, all output is structured).

#### Setup

| Command | Description |
|---------|-------------|
| `memex init` | Create SQLite DB and vault directory (idempotent) |
| `memex status` | Check if paths exist |

#### Ingestion

| Command | Description |
|---------|-------------|
| `memex register <file> [--source-url <url>]` | Register a local markdown file (source_url in frontmatter) as URL-node + extracted-node pair |
| `memex extract <url>` | Fetch a URL and store it as URL-node + extracted-node (idempotent; `--force` re-extracts in place) |
| `memex extract-ideas <node-id>` | Extract 3-5 key ideas from a node (lightweight, no full derive) |
| `memex capture` | Poll Telegram Saved Messages → inbox (read-only; per-source cursor — re-runs only fetch new messages; real source via `MEMEX_TELEGRAM_API_ID`/`MEMEX_TELEGRAM_API_HASH`, override with `--source`/`MEMEX_TELEGRAM_SOURCE`) |
| `memex ingest --from-inbox` | Ingest captured inbox items through the shared extract path (idempotent via canonical-key ledger; failed fetches stay pending and retry) |

#### Esplorazione

| Command | Description |
|---------|-------------|
| `memex list [--kind --tier --trust-state --confidence --include-frozen --limit --offset]` | List nodes with optional filters (URL-nodes hidden unless `--kind url`; frozen nodes hidden unless `--include-frozen`) |
| `memex show <node-id>` | Show node details: URL-node = metadata only; extracted/derivation = content + trust state + check failures |
| `memex search <query> [--include-frozen]` | Keyword search over derivations AND L0 metadata (title/URL/key); frozen nodes are skipped by default |
| `memex ideas [query]` | Search across extracted ideas (empty query = all ideas) |

#### Derivazione

| Command | Description |
|---------|-------------|
| `memex derive <node-id>` | Generate a notes-tier derivation from an extracted/L0 node (agent via `MEMEX_AGENT`) |
| `memex derive --all [--limit N]` | Batch-derive all un-derived L0 nodes (default: all; `--limit 0` also means no cap) |
| `memex synthesize <node-id> [<node-id> ...]` | Generate a synthesis-tier derivation from one or more nodes |
| `memex revalidate <node-id> \| --all [--limit N]` | Re-run today's gate on existing nodes: writes only `trust_state`/`check_failures`/`evidence`, never the markdown; exit 1 when a trusted node falls to `draft` |

#### URL resolution

| Command | Description |
|---------|-------------|
| `memex resolve [url]` | Resolve a URL through resolution rules (arXiv, GitHub, Wikipedia) |
| `memex resolve-agent <url>` | Resolve a URL using an external agent (Pi/Claude) with a browser |
| `memex cookies-export <domain>` | Export cookies for a domain (e.g. x.com) to use with resolve-agent |

#### Contested & review

| Command | Description |
|---------|-------------|
| `memex contradict <target-id>` | Write a contradicts edge targeting a node, triggering contested propagation |
| `memex relate <source-id> <target-id>` | Write an associative edge (related\|refines) between two nodes |
| `memex review` | Batch-generate review proposals for all pending contestation events |
| `memex review list` | Show the review queue (pending events + proposals) |
| `memex review accept/reject/dismiss <proposal-id>` | Adjudicate a review proposal |

#### Vault & sync

| Command | Description |
|---------|-------------|
| `memex delete <node-id> [--cascade]` | Remove a node (logical delete, no file removal). Cascade removes descendants |
| `memex stats` | Vault statistics dashboard (counts by kind/tier/trust/confidence, coverage, frozen) |
| `memex render` | Project SQLite graph -> YAML frontmatter + wikilinks on markdown files |
| `memex list --synthesis-statement "<substring>"` | Substring match against derivation synthesis statements |
| `memex backfill-synthesis [--dry-run]` | One-shot migration: parse `> Synthesis:` markers from existing derivation files into the structured column |
| `memex ontology [--check]` | Generate docs/ONTOLOGY.md from the Rule registry |
| `memex sync [--no-push] [--install-hooks]` | Commit vault state: render → git add → commit → push in one shot; the summary includes the frozen-node count. `--install-hooks` writes a git post-merge hook that auto-renders after pull |

#### Integrità & frozen

| Command | Description |
|---------|-------------|
| `memex check` | Re-validate every locator (content files, `derived_from` targets, dead sources). Read-only; exit 1 on findings |
| `memex freeze <node-id> --reason <text>` | Keep a node as historical reference but exclude it from `list`/`search` active views |
| `memex thaw <node-id>` | Return a frozen node to active views |

#### Diagnostica

| Command | Description |
|---------|-------------|
| `memex version` | Show the installed memex version (semver) |

All data commands accept `--db <path>` and `--vault <path>` (or set `MEMEX_DB` / `MEMEX_VAULT` env vars; CLI flags take precedence). Auto-detected defaults: Obsidian vault via `~/.obsidian`, DB at `<vault>/.memex/memex.db`.

## Design

- **[CONTEXT.md](CONTEXT.md)** — the glossary (ubiquitous language).
- **[docs/ARCHITECTURE.md](docs/ARCHITECTURE.md)** — vision, architecture map, open questions, non-goals.
- **[docs/adr/](docs/adr/)** — the architectural decisions (0001–0017) and *why* each was made.

## Develop

```bash
uv sync                       # install dependencies
uv run --no-project python guards/ruff_ratchet.py                # anti-slop ratchet (CI)
uv run --no-project --with ruff==0.17.0 ruff check --no-cache --select E4,E7,E9,F src tests  # ruff default rules
uv run mypy                                                       # typecheck (CI)
uv run memex init --db /tmp/memex.db --vault /tmp/vault  # quick smoke test
uv run pytest tests/ --cov                                    # run the unit suite
uv run python tests/smoke_test.py                             # aggressive end-to-end smoke tests (real subprocess, ~160 checks)
```

### Releasing

Semver (`MAJOR.MINOR.PATCH`): bump `version` in `pyproject.toml` and move `CHANGELOG.md` entries out of `[Unreleased]` into `[X.Y.Z] — <date>`, merge via PR, then tag the merged commit (`git tag vX.Y.Z && git push origin vX.Y.Z`). `memex version` reads the installed package metadata — no other copy. See `AGENTS.md` → Releasing.

All output is JSON (AXI standard) — pipe to `jq` or your agent's tools.

## Test injection (env vars)

Tests inject fake collaborators without touching network or paying for LLM calls:

| Env var | Where | Effect |
|---|---|---|
| `MEMEX_AGENT` | `memex derive`, `extract-ideas`, `synthesize`, `revalidate`, `review` | Replaces the default `DemoAgent` with a module:Class string (e.g. `tests.fake_llm_client:FakeAgent`, `memex.derivers.pi:OMPRpcAgent`, or `memex.derivers.claude_code:ClaudeCodeAgent`). Omit to use `DemoAgent` (no API key needed, hardcoded output). |
| `MEMEX_JUDGE` | `memex derive`, `synthesize`, `revalidate` | Judge agent for the always-on LLM validations (V1 evidence support, V2 re-elaboration quality). Defaults to the derive agent; set to a stronger model via `module:Class`. |
| `MEMEX_VALIDATION` | `memex derive`, `synthesize`, `revalidate` | `off` disables only the LLM-judged criteria (V1–V2); the deterministic checks D1–D6 never opt out. |
| `MEMEX_RESOLVER` | `memex derive`, `synthesize`, `revalidate` | Evidence resolver mode for deterministic grounding of SUPPORTED claims: `deterministic` (default, zero dependencies; token-coverage gate ≥ 0.6 over ≥ 2 content tokens). `auto` and `extractive:<model>` are accepted but warn loudly and degrade to deterministic until the extractive slice ships. |
| `MEMEX_TELEGRAM_API_ID` | `memex capture` | Required Telegram API id for the real Telethon source |
| `MEMEX_TELEGRAM_API_HASH` | `memex capture` | Required Telegram API hash for the real Telethon source |
| `MEMEX_TELEGRAM_SESSION` | `memex capture` | Telethon session file (default `~/.memex/telegram.session`) |
| `MEMEX_TELEGRAM_SOURCE` | `memex capture` | Telegram source as module:Class override (e.g. `tests.fake_telegram_source:FakeTelegramSource`); falls back to the real Telethon source |

All agent, validator, and source overrides follow the `module:Class` import-string convention so the seam is a one-line change with no monkeypatching.

Note: `MEMEX_RESOLVER` (evidence grounding, above) is unrelated to `MEMEX_RESOLVER_CMD`, the external command `memex resolve-agent` shells out to for browser-assisted URL resolution.

## Sharing between devices

The vault folder (markdown files + SQLite DB) can be shared between machines via git.

### Bootstrap

```bash
# Device A — pick a path, init, then git init
mkdir -p ~/vault
cd ~/vault
memex init
# export MEMEX_VAULT=~/vault in your shell rc so every command finds it
git init
echo -e ".obsidian/\n.cache/\n__pycache__/\n*.pyc\n*.pyo" > .gitignore
git add -A && git commit -m "init"
```

### Clone on device B

```bash
git clone <remote> ~/vault
# export MEMEX_VAULT=~/vault in your shell rc
memex init                    # idempotent — safe on existing DB
memex sync --install-hooks    # install auto-render on git pull (optional)
```

### Daily sync

```bash
# On either device — all three steps in one command:
memex sync

# On the other device — pull + auto-render (if hooks installed):
git pull                       # post-merge hook auto-runs memex render

# Without hooks:
git pull && memex render
```

`memex sync` does render → `git add -A` → `git commit -m "sync"` → `git push`.
Use `--no-push` to skip the push step (e.g. batch multiple changes before pushing).

### Git hooks (optional)

```bash
# Install a post-merge hook so every `git pull` auto-runs memex render:
memex sync --install-hooks
```


### Remote and credentials

`memex sync` calls `git push` without specifying a remote — it uses the default
remote configured in the vault repo. Set it up once:

```bash
git remote add origin <url>   # GitHub, GitLab, your own server, etc.
```

Credentials are handled entirely by git: SSH keys, `git-credential-libsecret`,
`git-credential-oauth`, tokens in `~/.netrc` — anything git supports.
`memex sync` never touches credentials, never asks for a password, never
manages tokens. If `git push` fails for auth, git's error is reported verbatim.

### `memex` must be on PATH

The git hook (`memex sync --install-hooks`) writes `exec memex render --vault …`.
It only works if `memex` is installed and reachable on PATH (e.g. via
`pip install memex` or `uv tool install memex`). During development, edit the
hook manually to point at `uv run python -m memex.cli render` instead.

See [ADR-0015](docs/adr/0015-shared-vault-git-sync.md) for rationale and tradeoffs.
