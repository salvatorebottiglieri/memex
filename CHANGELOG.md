# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [Unreleased]

### Added

- `memex derive --force [<node-id> | --all] [--limit N]` regenerates an
  existing derivation in place (issue #175): same node id and same
  `content_path`, so the `derived_from` edge and any synthesis citing it stay
  valid, but the prose is rewritten atomically (temp file + `os.replace`, a
  failed run leaves the old markdown byte-identical and no temp file behind)
  and the deterministic checks plus the validation DAG re-run as for a fresh
  derivation. Status `re_derived` carries the new `trust_state`. Without the
  flag the command still answers `already_derived` and writes nothing.

- `memex revalidate [<node-id> | --all] [--limit N]` re-runs today's
  deterministic checks and validation DAG on an existing node (issue #171).
  It loads the node's content file and its provenance parents exactly as
  `derive` does, then writes back only `trust_state`, `check_failures` and
  `evidence` — the markdown file is never touched, so the re-judgement is a
  measurement, not a rewrite. One JSON object per node plus a `--all`
  summary; exit 1 when a trusted node falls to `draft`, 0 otherwise.

- Vault-wide locator integrity and frozen nodes (issue #120, ADR-0019):
  `memex check` re-validates every `content_path` and `derived_from` locator
  against the current vault (read-only, exit 1 on findings);
  `memex freeze <id> --reason` keeps a node as historical reference while
  excluding it from `list`/`search` (visible again with `list
  --include-frozen`), and `memex thaw <id>` reverses it. `sync` and `stats`
  report the frozen count.

### Changed

- The gate has ONE implementation (issue #173): `validators.validate.apply_gate`
  runs the whole sequence — D1–D6 → V1–V2 → the merged verdict → the state
  columns (`trust_state`/`check_failures`, then `evidence`) — and `derive`,
  `synthesize` and `revalidate` all call it. `derive` and `revalidate` used
  to carry two copies of that sequence, which could drift silently (a
  criterion applied to one path only, a different order of the writes):
  nothing in the suite complained until a real case behaved differently. No
  behaviour change — same inputs, same order, same verdict.

- D7 tolerates a proportional share of ungrounded *prose* claims (issue
  #169): up to `max(1, 10%)` of the claims D7 examined — `TOLERATED_SHARE` —
  ride `check_failures` with the non-fatal `quality` tag instead of drafting
  the node, while a claim whose digit-bearing word of any length (`5G`,
  `2024`) is absent from its parent stays fatal. The bridge is reversible: `TOLERATED_SHARE = 0` restores the
  pre-#169 all-or-nothing gate.

- The derivation prompt asks for the source's own words: every body sentence
  must be a quote or near-quote, anything in the model's own words belongs in
  `## Synthesis` (issue #167). All five derivation prompts (three inline, two
  reader) compose the same rules from `memex/derivers/prompts.py`, using the
  strictest rule 2, so `anthropic` and `claude_code` also forbid preambles and
  meta-claims about a source, and inline links name the link key the source
  list gives.

- CI now enforces `mypy` on `src` and a coverage gate (`--cov`, fail under
  85%; subprocess CLI runs are measured). Fixed the 57 type errors this
  surfaced; no behaviour change except `parse_derive_response`, which now
  falls back to the regex path when the JSON `prose` is not a string.
- `render` (and therefore `sync`) keeps writing markdown for frozen nodes, as
  ADR-0019 requires; only `list`/`search` exclude them.
- Removed the work-in-progress `Status` line from the README.

### Fixed

- `memex search` no longer crashes on a match that only the canonical key or
  the source URL can explain (issue #162): the L0-metadata pass named the
  match with a label (`key`, `url`) the `source` row does not carry as a
  column, so reading the matched value raised `IndexError` and the command
  exited 1 with a traceback. Every label now reads the column it names
  (`canonical_key` for a canonical-key match, `source_url` for a URL match),
  and such a match returns its row; `match_type` reports `canonical_key`
  where it used to report `key`.

- D7 grounding gate (issue #164): a SUPPORTED claim is grounded against the
  claim's own span — the `evidence_hint` is only the preferred locator (its
  tighter span is tried first, best provenance), so a claim longer than the
  hint's sentence no longer drafts every real derivation, while a fabricated
  claim still fails the gate.

## [0.2.0] — 2026-10-27

### Added

- Validation family (issue #145): always-on LLM-judged criteria (V1 evidence
  support, V2 re-elaboration quality) run as a dependency-ordered DAG
  (V1 → D7 → V2) over the deterministic checks (D1–D6). `MEMEX_VALIDATION=off`
  disables only the LLM criteria; `MEMEX_JUDGE` selects the judge (default =
  the derivation agent). The gate failures D6/D7/V1/V2 carry two-level
  severity tags (fatal vs quality) in `check_failures`; the pre-persistence
  `MEMEX_VALIDATOR` gate and
  the `quality_failed` status are replaced by draft + annotations
  (supersedes ADR-0016, see ADR-0018).
- Deterministic evidence resolution (issue #152): judges emit only
  references — V1 verdicts cite the parent (`parent_key`) plus an optional
  `evidence_hint` locator that MAY be paraphrased, never evidence text —
  and the system resolves the grounding span deterministically (sliding
  window + token coverage over the normalized source; fail-closed gate:
  ≥ 0.6 coverage over ≥ 2 content tokens). Grounded SUPPORTED claims
  persist one evidence record each (`{claim_index, parent_key, span_text,
  confidence, resolver}`) in a new `evidence` JSON column on the node
  (open-time migration). D7 can falsify SUPPORTED (ungrounded → fatal,
  system overrides judge) but never overturns UNSUPPORTED. `MEMEX_RESOLVER`
  selects the mode: `deterministic` (default, zero dependencies); `auto` /
  `extractive:<model>` warn loudly and degrade to deterministic until the
  extractive slice ships. Completes the reference-based principle of #151
  for evidence (LLMs reference, the system inserts/resolves).
- Telegram capture: `memex capture` polls Telegram Saved Messages (Telethon) and appends one inbox row per URL, advancing a per-source cursor (ADR-0006) so re-runs only fetch new messages. Backed by new cursor/inbox store tables (open-time migration).
- Inbox ingest: `memex ingest --from-inbox` runs pending inbox items through the shared extract path; canonical-key dedup makes it idempotent and non-destructive (ADR-0007), with failed fetches left pending for retry.

### Removed

- **Breaking:** the opt-in adversarial validation gate (ADR-0016) is gone:
  the `MEMEX_VALIDATOR` env var, `validate_derivation()`, and the
  `quality_failed` status. Quality is now checked by the always-on
  validation family (see ADR-0018): nodes that fail land as `draft` with
  per-criterion annotations in `check_failures`. Use `MEMEX_JUDGE` to pick
  the judge agent and `MEMEX_VALIDATION=off` to disable only the LLM
  criteria.

## [0.1.0] — 2026-08-06

### Added

- Core JSON-only CLI (AXI standard) — init, status, list, show, search, ideas, stats, resolve, cookies-export, render, delete, backfill-synthesis, ontology, sync.
- Versioning: `memex version` (JSON) and `memex --version` — both read from package metadata (importlib.metadata), no hardcoded copy.
- Ingestion: `register` creates a URL-node + extracted-node pair; `extract` fetches URLs via per-type fetchers (web, YouTube transcripts, reference-based document reading).
- Idea extraction (`extract-ideas`) with batch mode and idea search (`ideas`).
- Derivation: notes-tier (`derive`) and synthesis-tier (`synthesize`) via pluggable LLM agents (demo, OMP RPC, Claude Code), with `derive --all` batching.
- Adversarial quality validation of derivations via a separate validator agent (`MEMEX_VALIDATOR`). *(Superseded in [0.2.0] by the always-on validation family — see the validation-family entry above and ADR-0018.)*
- Contested propagation and review workflow: `contradict`, `relate`, `review` accept/reject/dismiss, with staleness propagation.
- Obsidian rendering: `render` projects the SQLite graph into markdown frontmatter and wikilinks (ADR-0008), with vault auto-detection.
- Git sync: `sync` commits vault state and pushes in one shot; post-merge hook auto-renders on pull.
- Resolution rules for arXiv/GitHub/Wikipedia (`resolve`) and browser-assisted agent resolution (`resolve-agent`).
- CI: pytest + ruff on push/PR.
