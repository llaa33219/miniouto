# Storage Layer

The `storage/` subpackage is the **only layer in miniouto that reads from or writes to the filesystem** (apart from the `tools/` subpackage, which mutates files as part of executing agent actions). Everything is human-inspectable plain text: TOML for config, Markdown for styles, JSON for session history.

All paths are rooted at `~/.miniouto/` and can be overridden via the `MINIOUTO_HOME` environment variable.

## Filesystem layout

```
~/.miniouto/                      (or $MINIOUTO_HOME)
├── providers.toml                # provider configurations (one top-level TOML table per provider)
├── settings.toml                 # GLOBAL DEFAULT provider / style / session / theme (+ subagent_*)
├── session-config/
│   └── <session>.toml            # that session's PINNED provider trio (outo + subagent)
├── style_repos.toml              # recorded repo URLs added via `style add` (re-fetched by `style update`)
├── style/
│   ├── default.md                # seeded + force-refreshed from src/miniouto/default_style/default.md
│   ├── coding.md                 # force-refreshed from src/miniouto/default_style/coding.md
│   ├── coding-pro.md             # force-refreshed from src/miniouto/default_style/coding-pro.md
│   ├── coding-work.md             # force-refreshed from src/miniouto/default_style/coding-work.md
│   ├── coding-ultra.md            # force-refreshed from src/miniouto/default_style/coding-ultra.md
│   └── coding-simple.md           # force-refreshed from src/miniouto/default_style/coding-simple.md
├── skills/                        # BUNDLED per-style skills, seeded + force-refreshed by ensure_dirs() (73 skills)
│   ├── default-skills/skills/<skill>/SKILL.md       # from src/miniouto/default_style/skills/default/ (2 skills)
│   ├── coding-skills/skills/<skill>/SKILL.md        # 1
│   ├── coding-work-skills/skills/<skill>/SKILL.md   # 19
│   ├── coding-pro-skills/skills/<skill>/SKILL.md    # 17
│   ├── coding-ultra-skills/skills/<skill>/SKILL.md  # 28
│   └── coding-simple-skills/skills/<skill>/SKILL.md  # 6
├── sessions/
│   └── <name>.json               # conversation history per session
├── sessions-index.json           # DERIVED lister index for sessions/ (core of `list_sessions_with_meta`); rebuildable
├── subagent-results/
│   └── <id>-<YYYY-MM-DD-HH-MM>.md   # one markdown file per finished delegated `chat` run
├── inbox/
│   └── <session>/                # cross-process messages (core/inbox.py)
│       └── <YYYYMMDD-HHMMSSffffff>-<6hex>.json
├── owners/                       # created on the first claim, not by ensure_dirs()
│   └── <session>.json            # ownership marker: the live process bound to drain that session (core/owner.py)
├── spawn-logs/
│   ├── <id>.json                 # liveness marker — `chat --bg` runs (core/spawn_state.py) and automatic wake runs, `wake-<id>` (core/wake.py)
│   └── <id>.log                  # that run's stdout+stderr (only for --bg and wake runs)
├── computer-screens/
│   └── <screen>-<YYYY-MM-DD-HH-MM-SS>.art   # screen captures from the Computer tool
│       (+ matching .png siblings for screenshots)  # newest 100 files kept (MAX_CAPTURE_FILES), oldest pruned per write
│                                         # (action="screen"; action="screenshot" writes the
│                                         # same art best-effort as a sibling of its capture)
├── logs/                         # failure-<session>.log (failed-turn diagnostics)
```

Skills live **outside** `~/.miniouto/`, in two default roots: the invocation directory's `./skills/<name>/SKILL.md` (project-local, first) and `~/.agents/skills/<name>/SKILL.md` (the Anthropic convention). `storage.skills.list_skills(None)` reads both in that order; `list_skills(directory)` reads a named root — that is how a style's `{skills:<dir>…}` token lists project-local or Claude-style skill directories; only the default root is the harness-wide convention. See `docs/skills.md`.

The `skills/` tree in the diagram above is the **one exception**: it holds miniouto's own bundled per-style skills, seeded from the package (see `ensure_dirs()` step 3 below) — shipped defaults, not user content. Nothing adds this tree to a catalog implicitly (`core/runtime.py:_resolve_skill_roots(arg)` takes no style): a bundled style names its own root in a **Style skills** paragraph as `{skills:{miniouto-home}/skills/<style>-skills/skills}` — the `{miniouto-home}` token is replaced with `str(storage_paths.ROOT)` at call time, before the `{skills…}` pass, so the body never hardcodes the path and it follows `MINIOUTO_HOME` — and that spelling is the only way the tree reaches the catalog: `list_skills(None)` does not read it and `miniouto skill list` does not show it, while `get_skill(name, style=…)` searches the bundles first, so `miniouto skill show <name>` finds a bundled skill by name. See `docs/skills.md` § *Bundled per-style skills*.

One more tree lives **outside** `~/.miniouto/` as well, and **project-local by design** — summary documents, under the directory miniouto was invoked from:

```
<cwd>/.miniouto/summary/          ← NOT under ~/.miniouto/, and not under MINIOUTO_HOME
└── <session>/
    ├── 00-overview.md            # required
    └── NN-<topic>.md             # optional, any number
```

The harness itself never writes here: the **model** writes these files with `Bash` when the summary request arrives (`core/summary.py:summary_dir_for` → `<INVOCATION_CWD>/.miniouto/summary/<session>/`), and `continue_session` only validates the folder. It is project-local on purpose so a summary can be read, reviewed and committed with the work it describes. Nothing else may write there.

## Path constants

Defined in `src/miniouto/storage/paths.py`:

```python
ROOT               = Path(os.environ.get("MINIOUTO_HOME") or Path.home() / ".miniouto").expanduser()
PROVIDERS_FILE     = ROOT / "providers.toml"
SETTINGS_FILE      = ROOT / "settings.toml"
STYLE_DIR          = ROOT / "style"
STYLE_REPOS_FILE   = ROOT / "style_repos.toml"
SESSION_DIR        = ROOT / "sessions"
SUBAGENT_RESULTS_DIR = ROOT / "subagent-results"
LOG_DIR            = ROOT / "logs"
INBOX_DIR          = ROOT / "inbox"
SPAWN_LOG_DIR      = ROOT / "spawn-logs"
COMPUTER_SCREENS_DIR = ROOT / "computer-screens"
SESSION_CONFIG_DIR  = ROOT / "session-config"
SESSION_INDEX_FILE  = ROOT / "sessions-index.json"   # DERIVED — rebuilt on demand, never hand-edited
STYLE_SKILLS_DIR    = ROOT / "skills"                # seed target for the bundled per-style skills
BUNDLED_STYLE_DIR   = Path(__file__).parent.parent / "default_style"   # the in-package style + skill bundles
BUNDLED_SKILLS_DIR  = BUNDLED_STYLE_DIR / "skills"
```

`ensure_dirs()` (called by the CLI root callback before every command):
1. Creates `ROOT`, `STYLE_DIR`, `SESSION_DIR`, `SUBAGENT_RESULTS_DIR`, `LOG_DIR`, `INBOX_DIR`, `SPAWN_LOG_DIR`, `COMPUTER_SCREENS_DIR`, `SESSION_CONFIG_DIR` if missing. It does **not** create `owners/` (the first `core/owner.py:claim` does) nor `sessions-index.json` (the first session listing builds it) — both are on-demand artifacts, and a missing one is simply rebuilt.
2. For every `*.md` in the bundled `src/miniouto/default_style/` package data, overwrites the matching `STYLE_DIR/<name>.md` with the current bundled content **whenever the content differs** — bundled templates are force-refreshed, so editing a bundled style in place does not survive a reinstall/relaunch. To customize a bundled style, copy it to a new name. Files whose names do not match a bundled template are left untouched.
3. Seeds the bundled per-style skills (`_seed_bundled_skills()` → `_sync_skill_dir()`): for every `BUNDLED_SKILLS_DIR/<style>/<skill>/…`, writes each file to `STYLE_SKILLS_DIR/<style>-skills/skills/<skill>/…` when it is **absent or its bytes differ** from the bundle — the same force-refresh as the style files, and it covers supporting files next to a `SKILL.md`, not just the `SKILL.md` itself. Nothing under the target is ever deleted, so a skill or file you added beside the bundled ones survives. `STYLE_SKILLS_DIR` itself is not created by step 1; it appears on the first successful seed. A missing bundle directory or an OS error (read-only storage) is a silent no-op, so `ensure_dirs()` never fails on it. Unlike the style files, a bundled skill renamed or removed from the package leaves its old seed behind as an orphan — the seeder has no cleanup step.

## File format schemas

### `providers.toml`

```toml
# Miniouto provider registry
# One top-level TOML table per provider (keyed by the provider name).
# Created/updated via `miniouto provider add` (catalog) or `miniouto provider custom add`.

[openai]
name = "openai"
api_format = "openai"          # one of: openai, openai-response, anthropic, google
source = "custom"              # "custom" (manual), "modelslist" (added from the catalog), or legacy "lma"
base_url = "https://api.openai.com/v1"   # empty values are omitted on write; defaulted on read
api_key = "sk-..."
default_model = "gpt-5.5"      # used when neither chat --pm nor the session pin names a model

[anthropic]
name = "anthropic"
api_format = "anthropic"
source = "modelslist"          # added via `provider add Anthropic …`
catalog_dialect = "anthropic"  # selected modelslist format id; omitted for legacy/custom records
base_url = "https://api.anthropic.com"  # that format's exact baseUrl, verbatim
default_model = "claude-opus-4.5"

# Optional per-provider model-cap overrides (set when the provider is added,
# via the TUI `+ add custom…` wizard, or by hand here). When present they win
# over anything modelslist reports for the
# default_model — useful for hand-added endpoints the catalog does not list.
# Both are omitted on write when unset.
max_context_window = 128000
max_output_tokens = 8000
```

Each provider is a **top-level TOML table named after the provider** (e.g. `[openai]`, not `[providers.openai]`). The `Provider` dataclass in `storage/providers.py` has an `extra: dict` field for unknown keys — they're preserved through round-trips so future fields won't be lost.

Notes on the on-disk format:
- Empty-string fields (`base_url=""`, `api_key=""`) are **omitted on write** by `Provider.to_dict()` (which filters `None`/`{}`/`""`). `from_dict()` restores them to defaults on read, so round-trips cleanly.
- `name` is redundantly stored inside the table body (it is also the table key); `from_dict(name, body)` ignores the body's `name` for the field but does not put it in `extra`.
- `source` is always written (its default `"custom"` is non-empty so survives the filter).
- `catalog_dialect` records the selected modelslist format id (`openai`, `openai-responses`, `anthropic`, `google`). Changing Compatibility in the TUI rewrites it together with `api_format` and that format's `base_url`; these endpoint fields are provider-global, not session-pinned. Empty/missing preserves legacy catalog and custom records.
- `extra` (default `{}`) is omitted on write and reconstituted as unknown keys on read.

### `settings.toml`

```toml
provider = "openai"     # global DEFAULT provider name (must match a top-level table in providers.toml)
model    = ""           # the outo model — written WITH provider/reasoning as one pair; empty = the provider record's default_model
reasoning = ""          # the outo reasoning effort — same pair; empty = the provider record's reasoning_effort
style    = "default"    # default style (must exist in ~/.miniouto/style/)
session  = "default"    # active session name; written by PLAIN `miniouto chat` (`_is_plain_run`: no --role/--alarm-session/--return/--bg) and by TUI user actions (first dispatch, session picker, "new session"). Delegated runs never write it, including across hand-offs; their explicit `ChatOptions.session` selects routing without touching this global fallback.
theme    = "miniouto"   # TUI theme name. `miniouto` is the harness's own dark theme (`cli/tui/theme.py:MINIOUTO_THEME`); any other REGISTERED name — the ported stock themes, e.g. `gruvbox` — replaces it, and the TUI writes back whatever is picked at runtime (Ctrl+P → Theme). An unregistered name falls back to `miniouto` rather than failing the launch.
subagent_provider = ""  # optional; subagent provider override (empty = inherit outo's provider)
subagent_model    = ""  # optional; subagent model override (empty = subagent provider's default_model, else inherit outo's model)
subagent_reasoning = "" # optional; subagent reasoning-effort override (empty = subagent provider's reasoning_effort, else auto)
```

All nine keys are optional. Missing keys fall back to: empty string for `provider`/`model`/`reasoning`/`subagent_provider`/`subagent_model`/`subagent_reasoning`, `"default"` for `style`/`session`, and `"miniouto"` for `theme`.

`provider` / `model` / `reasoning` are ONE paired choice: the TUI writes all three together, and `settings.update(provider=...)` swaps the model (and the effort) with the provider, so the pair can never name two different providers at once. The provider RECORD's `default_model` / `reasoning_effort` answer where nothing else names a model — they describe the ENDPOINT, while these three describe the INSTALLATION.

**A named provider always carries a model.** `settings.save` completes a provider whose model is missing from that provider's own record, so the file never holds "provider but no model" — the state every reader would otherwise have to guess about. Only a provider that JUST CHANGED is completed: clearing the model on its own keeps its documented meaning ("hand that key back to the default"). The same rule applies to the `subagent_*` trio and to the session pin below.

This file is the **global default** half of the resolution chain — what a session with no pin, and the next fresh session, resolve. The per-session half is `session-config/<session>.toml` below; `core/runtime.py:default_provider_config` computes this half, which storage never imports.

### `session-config/<session>.toml`

One file per session: the config that session is pinned to.

```toml
provider = "openai"
model = "gpt-5.5"
reasoning = "high"
subagent_provider = ""     # empty = follow the global default at read time
subagent_model = ""
subagent_reasoning = ""
style = "coding-work"      # the style this session runs under
```

Semantics (`storage/session_config.py`):

- **Resolution order, per key:** the explicit per-call override (`chat --pm`) > **this session's pin** > the global default (`settings.toml` + the resolved provider record's `default_model` / `reasoning_effort`). See `docs/core.md` § `resolve_runtime_from_settings`.
- **A stored value is CONCRETE; `""` means "follow the global default at read time."** The pin is a set of overrides *on* the default, not a replacement for it: `set_fields(session, model="")` hands that one key back without touching the others. `as_dict()` drops empty keys on write, so an unset key is simply absent from the file.
- **A named provider always carries a model.** `set_fields` completes a provider whose model is missing from that provider's own record, so the pin never holds "provider but no model" — the state every reader would otherwise have to guess about. Only a provider that JUST CHANGED is completed; clearing the model on its own keeps its documented meaning ("hand that key back to the default").
- **Freeze at first use.** `effective(session, default=…)` materializes the pin: a session with no file gets the current global default written as its pin and that value returned. A model switch made by the TUI in another process can never redirect a session that is already running.
- **Seeding is copy-if-absent.** `seed_from(new, source)` copies a source session's pin into a freshly minted one — a delegated run's `chat-`/`spawn-` name, a summary hand-off's `cont-*` name, the TUI's "new session". A session that already carries a pin keeps it, and a source with no pin seeds nothing (the new session freezes the default itself).
- Writes are atomic (tmp + `os.replace`), and a **corrupt pin is treated as absent**, not raised over — the session simply follows the default again (the same tolerance `sessions.load` applies).
- Nothing else writes here. A TUI **provider/model** edit writes the pin **and** the global default at once (`cli/tui/config.py:_persist_trio`), so the edit survives a later default change while the newest choice still reaches other processes and the next session. A TUI **style** edit goes through `core/runtime.py:set_active_style`, which writes the pin of the session making the change AND the global default, after freezing the existing sessions' styles into their own pins — so the last style chosen is the default for the next session, and the sessions already running keep the style they are on.
- The **style** key resolves as: explicit `--style` > this session's pin > the global `settings.style` > `"default"`. It is pinned like the model, for the same reason.
- **Choosing a style makes it the default AND leaves the running sessions alone.** `core/runtime.py:set_active_style` (the TUI's style picker and `miniouto style set` both call it) writes the global default and then freezes the style of every EXISTING session into that session's own pin (`freeze_style` — the `style` key only, never the provider trio). A session that already pins a style keeps it; one without a pin freezes the style it was running under. The new default therefore applies to sessions started from now on, and never to a conversation already under way.

The `Settings` dataclass in `storage/settings.py` exposes `merge(overrides) -> Settings` — non-empty/non-None override values win. `to_dict()` drops empty values (same rule as `Provider`). Because `merge()`/`update()` skip empty strings, the `subagent_*` keys cannot be *cleared* through `update()` — `cli/subagent.py`'s `clear` command uses `save(replace(load(), subagent_provider="", subagent_model="", subagent_reasoning=""))` instead (and `set --reasoning ""` does the same for the reasoning key alone).

### `sessions/<name>.json`

Schema v2 (`"version": 2`). Two sections with distinct jobs:

```json
{
  "version": 2,
  "session": "<name>",
  "updated": "2026-07-23T10:34:12Z",
  "cwd": "/home/luke/miniouto",   # launch directory, stamped on the first turn only
  "redirect_to": "cont-20260723-105900-3f9ab2",  # set when this session was summarized: the session continuing it
  "history": [
    {"role": "user", "content": "hello"},
    {
      "role": "assistant",
      "content": "",
      "tool_calls": [{"id": "call_abc", "name": "Bash", "arguments": {"command": "ls"}}]
    },
    {"role": "tool", "content": "file1.py\n", "tool_call_id": "call_abc", "name": "Bash"},
    {"role": "assistant", "content": "You have file1.py"}
  ],
  "turns": [
    {
      "ts": "2026-07-23T10:34:12Z",
      "user": "hello",
      "assistant": "You have file1.py",
      "events": [
        {"actor": "outo", "kind": "thinking", "text": "the user wants a listing…"},
        {"actor": "outo", "kind": "tool", "text": "Bash ls", "tool_name": "Bash"},
      {"actor": "outo", "kind": "tool", "text": "Bash miniouto chat …", "tool_name": "Bash", "detail": "miniouto chat \"edit the auth route\" --style coding-pro --role editor --bg --alarm-session default"},
      {"actor": "outo", "kind": "alarm", "text": "[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]\nDelegated run 'editor' (id: a1b2c3) finished (status: done).\nResult file: /home/luke/.miniouto/subagent-results/a1b2c3-2026-07-23-10-34.md …", "subagent_id": "a1b2c3", "subagent_name": "editor", "detail": "inbox:20260723-103641123456-9f2c0a"}
      ]
    }
  ]
}
```

- **`history`** — restorable model context: raw coreouto `Message.model_dump(mode="json")` dicts, **system messages excluded** (coreouto prepends a fresh system prompt on every `call()`, so persisting it would duplicate it — see coreouto `examples/21_loop_history.py`). Contains the *full* loop transcript: intermediate assistant messages, tool calls, and tool results. **Rewritten in full after every turn** from `Response.messages`, so it always matches what the model actually saw — there is **no** in-loop compaction, ever (summarization is explicit; see `core/summary.py`). Reloaded via `co.Message.model_validate`.
- **`turns`** — display-only log, appended once per turn. `events` are `LoopEvent` dicts (`actor`, `kind`, `text`, optional `tool_name` / `subagent_id` / `subagent_name` / `detail` / `msg_ref`). Every actor is `outo` — a delegated run is a separate process with its own transcript — while `subagent_id` / `subagent_name` still ride on the drained inbox event, so a completed run stays attributable in the record. Thinking/reasoning lives **only here** as `kind="thinking"` events: coreouto's providers never put thinking into history `Message` objects, so it is captured from the `ON_THINKING` hook and cannot be part of the restorable history. The TUI renders past sessions from `turns`.

Notes:
- **`cwd`** — the directory the session was **created** in (`paths_runtime.INVOCATION_CWD` at import), stamped by `begin_turn` on the **first turn only**, so a session belongs to one directory and later turns (even from another one) never overwrite it. It is purely presentational: the TUI session picker groups "This directory" first, then "Other directories" (`[basename] name`, or `[?] name` for legacy files with no cwd), and `miniouto status` prints `Sessions (this directory)` / `Sessions (other)`. The field is **additive** — `save()` writes it only when non-empty and `load()`'s v2 branch reads it, so `SCHEMA_VERSION` stays 2 and pre-existing files round-trip with `cwd=""` (they group as "other"). Sessions written before the field existed load unchanged.
- **v1 migration**: files without a `version` key (flat `messages` list) are migrated on load — records become `history` entries, and user/assistant pairs are synthesized into `turns`. The `(session created)` system marker is dropped.
- **`redirect_to`** — the **summarization redirect** (additive like `cwd`; `save()` writes it only when non-empty, so `SCHEMA_VERSION` stays 2 and pre-redirect files round-trip unchanged). `set_redirect(name, target)` stamps it on a session that already exists (a missing session and a self-reference are refused; an empty target clears the field) and **forwards pending inbox messages** to the target (`_forward_inbox` renames every `inbox/<name>/*.json` into the target's inbox, so an alarm that arrived before the hand-off is not stranded). `resolve_redirect(name) -> (final, chain)` follows the links to the final session — the chain names every hop starting with `name` — stopping at a cycle, a self-reference, a missing successor, or `REDIRECT_MAX_CHAIN = 64` entries (`redirect_chain(name)` is its chain half). It is stamped by `continue_session` and followed by INTERACTIVE triggers only: the alarm delivery, a TUI submission, `chat -c` / `chat --alarms -c`; plain viewing (the TUI session picker, `message list`) never follows it. `drain` follows the whole chain, delivering every queued message on the path.
- **Tolerant loading**: corrupt JSON, non-dict envelopes, and unknown record fields never raise — they yield an empty `SessionData`.
- **Media handling**: media tool results (Image/Video/Audio) are never persisted as media. coreouto's providers build them as raw API wire dicts via `Message.model_construct` (validation bypass), which fail `Message.model_validate` on reload — so `core/chat.py:_dump_message` flattens any content list containing media blocks to plain text (`[image omitted from restored history: image/png]` placeholder) at persist time — and a wire-dict list (the validation-bypassed shape) is flattened BEFORE any `model_dump`, so pydantic's serializer never sees the mismatched field and fires no `PydanticSerializationUnexpectedValue` warning on the per-iteration snapshots. A message whose blocks still fail JSON serialization (raw bytes) degrades to a text placeholder too, but **keeps `tool_call_id`/`name`/`tool_calls`** — dropping them would break tool_use/tool_result pairing and make the provider reject the whole restored request with HTTP 400.

Schema of one `history` entry (coreouto `Message`):

| Field | Type | Notes |
|---|---|---|
| `role` | `str` | `user` / `assistant` / `tool` (never `system`) |
| `content` | `str \| list[dict]` | str, or provider-shaped blocks (Anthropic interleaves `TextBlock`/`ToolCall` dicts) |
| `tool_calls` | `list[dict] \| null` | assistant-only: `{id, name, arguments}` (flat — coreouto `ToolCall`, **not** the OpenAI nested `function` shape) |
| `tool_call_id` | `str \| null` | tool-only: matches an assistant's `tool_calls[].id` |
| `name` | `str \| null` | tool-only: tool name (e.g. `Bash`) |

### `subagent-results/<id>-<YYYY-MM-DD-HH-MM>.md`

Written by `cli/chat.py:_write_answer_file` when a delegated run finishes (successfully, with an error, or Ctrl-C — all three go through the same `_complete` path, so a run can only ever produce one file and one alarm). The filename is `<job id>-<job start, local time, minute resolution>.md`; the directory is created on demand and the file is written atomically (`.tmp` + `os.replace`).

Format — **the final answer alone**. No meta header, no brief, nothing but what the run produced:

```markdown
<the delegated run's final answer>
```

On a failure the "answer" is the error line instead — `error: RuntimeError: kaboom` (or `stopped: cancelled` for a Ctrl-C), so the file is always readable without knowing the outcome.

The parent turn never sees that text as a tool result, so the file is the durable record of what the run did — and it is what the completion alarm names:

```
[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]
Delegated run 'editor' (id: a1b2c3) finished (status: done).
Result file: /home/luke/.miniouto/subagent-results/a1b2c3-2026-07-23-10-34.md — read this file (e.g. with `cat`) to see what it produced.
```

With no `--return` there is no file and the alarm carries the answer inline instead, capped at `MAX_ALARM_ANSWER_CHARS = 4000`. The alarm is a **synthetic user message**: it lands in `inbox/<session>/`, and the `BEFORE_LLM_CALL` hook (`core/runtime.py:_make_alarm_hook`) appends the drained text to the live coreouto message list, so it reaches `Response.messages` and therefore the session's `history`. Its first line is the single-source-of-truth constant `core.inbox.ALARM_HEADER`. That mid-turn path only exists while a turn is running; when the receiver is idle — the common case, since the run that delegated the work has usually already exited — `cli/chat.py:_deliver_alarm` follows the insert with `core/wake.py:ensure_wake`, which spawns a detached `miniouto chat --alarms -c --name <session>` run unless the session has a live owner (`owners/<session>.json`) or a wake already in flight (`spawn-logs/wake-<id>.json`).

### `inbox/<session>/<YYYYMMDD-HHMMSSffffff>-<6hex>.json`

The cross-process message inbox (`core/inbox.py`) — the durable hand-off from a detached `chat --bg` run (or a `miniouto message insert`, or a mid-turn TUI message) back to the session that launched it.

```json
{
  "kind": "alarm",                 // "alarm" | "user" — both are user messages to the model
  "text": "[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]\nDelegated run 'editor' …",
  "ts": "2026-07-23T10:36:41",
  "source": "chat",                // "chat" | "tui" | "cli" | …
  "meta": {"id": "a1b2c3", "role": "editor", "style": "coding-pro", "return_path": "/…/a1b2c3-2026-07-23-10-34.md"}
}
```

- The **filename stem is the message id** — the microsecond stamp sorts in insertion order, so `drain`'s ordering is independent of `listdir` order, and `LoopEvent.detail` carries `inbox:<id>` as the display de-duplication key.
- `insert` writes `<stem>.tmp` then `os.replace`s it into place: a drainer sees a message either not at all or complete, never half-written. `MAX_INBOX_MESSAGES = 200` are kept per session (`prune` deletes the oldest); text over `MAX_TEXT_CHARS = 100_000` is rejected.
- `drain` is `listdir → read → unlink`, and it unlinks only **after** a successful parse, so a crash re-delivers rather than drops. An unparseable file is renamed `<stem>.bad` and skipped — it never raises, same as session files. **A drain follows the redirect chain** (`resolve_redirect` first, then every session on the chain is drained, deduped by id, oldest first), so a message queued on a summarized session before its hand-off is delivered, not stranded; plain viewing (`message list`, the TUI session picker) never drains, so it never follows a redirect.
- **One consumer per session, deliberately.** Nothing serializes two drainers: whichever process lists the directory first unlinks the files and the other never sees them. Two live processes bound to one session would steal each other's messages — isolate them with a distinct `MINIOUTO_HOME` or session name instead of adding a locking protocol here.

### `spawn-logs/<id>.json` and `spawn-logs/<id>.log`

Liveness markers (`core/spawn_state.py`) for runs started with `miniouto chat --bg`, written next to the run's stdio log. The marker exists because an in-memory registry inside the *launching* process cannot tell another process whether that run is still going to alarm it. **Automatic wake runs use the same two files** with a job id of the form `wake-<YYYYMMDD-HHMMSS>-<6hex>` (a chained wake: `…#<depth>`): `role`, `style` and `return_path` are empty and `pid` is `null` for the instant between the marker write and `Popen` returning. The spawner (`ensure_wake`) writes the session into BOTH `alarm_session` and `session`; the wake run then re-writes its own marker as it works (`cli/chat.py:_marker`), and there `alarm_session` is empty — a wake arms no alarm. Either field names the session for a reader (`core/wake.py:_targets`). A wake's marker is written **before** its process starts (`core/wake.py:ensure_wake`) — that ordering is what stops two concurrent inserts from each spawning a wake — and it is finished by the run itself like any other.

```json
{
  "id": "a1b2c3",
  "role": "editor",
  "style": "coding-pro",
  "alarm_session": "default",       // the caller's session — receives the completion alarm
  "session": "spawn-20260723-103412-a1b2c3",  // the run's OWN session, where its transcript lives
                                    // (with --bg the two never coincide: a detached run generates its own)
  "return_path": "/home/luke/.miniouto/subagent-results/a1b2c3-2026-07-23-10-34.md",
  "status": "running",            // running | done | error | stopped
  "started": "2026-07-23T10:34:12",
  "finished": null,                // stamped by finish_marker() in the run's finally
  "log": "/home/luke/.miniouto/spawn-logs/a1b2c3.log"
}
```

Writes are atomic (tmp + `os.replace`) and `read_marker` never raises — a missing or corrupt marker yields `None`. `pending_spawns(session)` filters on `alarm_session`, returning every marker of that session still claiming `running` AND still backed by a live process (pid alive, recorded `/proc` start time still matching, at least one thread not exited) — that is the read API for "something may yet write an alarm here", and it is what a **monitor** reads (nothing in `miniouto chat` waits on it; a run returns and dies). The marker's separate `session` field is the run's own session, which is how a receiver of a completion alarm finds the transcript the run wrote (`cli/chat.py:_alarm_text` also names it on a `Session:` line). **Liveness is a promise, not a proof**: a SIGKILLed run never calls `finish_marker`, so its marker would say `running` forever — the process check is what stops that, since a marker whose process is gone is no longer pending (an unknown pid counts as alive, so an unanswerable question never silently releases a watcher). A pid is not a handle, so `pending_spawns` also compares the recorded `pid_start_time` with the pid's current one (`process_matches`): a recycled pid has a different start time and does NOT keep that marker pending. A force-killed, unreaped process is dead as well: it lingers as a zombie, for which `os.kill(pid, 0)` still succeeds and whose `/proc` start time is still readable, so liveness is decided from the process's THREADS (`is_pid_alive` → `_has_running_thread`) — dead only when every thread has exited, never from the leader thread alone (a main thread that called `pthread_exit` shows `Z` while its workers keep the process alive). When the thread table cannot be read — no `/proc`, an unreadable task directory, not one readable thread stat — the answer is unknown, and unknown stays alive.

`<id>.log` is the detached process's combined stdout+stderr. `_detach` opens it as `stdout=` and passes `stderr=subprocess.STDOUT`, which is what frees the child from any pipe and lets it outlive the `Bash` call that started it. A wake run's log is the same file for its own run, and it is where a chain that gave up leaves its note (`gave up after N chained wake(s); messages remain in session '<s>' — run \`miniouto chat --alarms -c --name <s>\``).

### `owners/<session>.json`

The session **ownership marker** (`core/owner.py`) — one file per session that a live process is currently bound to and draining. It is the fact automatic wake needs and cannot hold in memory: writer and owner are separate processes, so "will somebody read what I just inserted?" has to be answered from disk.

```json
{
  "session": "default",
  "pid": 48213,
  "boot": "9d1f4c2e7b8a4f0d9e3a6c5b2f1e0d4c",
  "kind": "tui",
  "started": "2026-12-13T05:00:00"
}
```

| Field | Type | Notes |
|---|---|---|
| `session` | `str` | The session name (redundant with the filename stem) |
| `pid` | `int` | The owning process. A dead pid means **no owner**, however recent the marker looks — a non-integer is rejected and reads as unowned |
| `boot` | `str` | A uuid minted **once per process**. The OS recycles pids, so a marker left by a crashed owner that later shares this process's pid must still read as "not mine"; `boot` is what tells the two apart. Internal — it is never reported by `miniouto status` / `session status` |
| `kind` | `str` | `"tui"` (the running TUI, which polls its inbox every second) or `"chat"` (a one-shot `chat` run, mid-turn) |
| `started` | `str` | Local time, second resolution, when the claim was first written (a re-claim by the same process keeps the original) |

- **Who writes it.** The process that owns the session: the TUI in `ChatTUI._pin_session` (and it releases the previous session there; a refused claim is retried on each poll tick while nobody holds the session), and a one-shot `chat` in `cli/chat.py:_run_foreground` for the length of its turn. A summarization hand-off moves the claim to the new session. It is removed by the same process when it lets go — the TUI's `run_tui` `finally` and the chat run's `finally`.
- **Advisory, not a lock.** `claim` against a live owner returns `False` and writes nothing; the caller carries on regardless. Two live processes may both believe they own a session, and the inbox's one-consumer rule is what keeps that harmless. Nothing here ever refuses a second TUI or a second `chat`.
- **Liveness is read, never trusted.** `owner_alive(session)` is `False` for a missing marker, an unreadable one, a dead pid, and for this process's own *stale* marker (same pid, other `boot`). Corrupt content never raises: an unparseable file is simply unowned, because an unreadable marker must never turn into a refusal to deliver.
- The directory is created by the first claim, not by `ensure_dirs()`. Deleting the whole directory is safe — it only costs a redundant wake run per session.

### `sessions-index.json`

A **derived** index that makes listing sessions cheap (`storage/sessions.py:list_sessions_with_meta`). The session files are the only source of truth; the index is a cache that can be deleted at any time and is rebuilt by the next listing.

```json
{
  "version": 1,
  "dir_mtime_ns": 1765582800123456789,
  "entries": {
    "default": {"cwd": "/home/luke/miniouto", "mtime": 1765582799.5, "redirect_to": ""},
    "tui-20260723-103412-a1b2c3": {"cwd": "/home/luke/miniouto", "mtime": 1765582800.1, "redirect_to": "cont-20260723-105900-3f9ab2"}
  }
}
```

| Field | Type | Notes |
|---|---|---|
| `version` | `int` | `INDEX_VERSION = 1`. Any other value makes the whole index invalid, so a future format change only costs one rebuild |
| `dir_mtime_ns` | `int` | `sessions/`'s `st_mtime_ns`, sampled **before** the scan that produced the entries. A directory's mtime moves when a file is created, deleted or renamed into it — which is how a session added or removed by another process is detected |
| `entries` | `dict` | One row per session file, keyed by name: `cwd` (launch directory, `""` when absent), `mtime` (the file's `st_mtime`), `redirect_to` (the summarization pointer, `""` when none). `list_sessions_with_meta()` returns `(name, cwd, mtime)` from here, mtime-descending |

**How a listing uses it.** `list_sessions_with_meta()` reads the index and trusts it only when **both** checks pass: the stored `dir_mtime_ns` equals the directory's current `st_mtime_ns`, and the number of entries equals the number of `*.json` files (`os.scandir`, no file reads). Otherwise — no index, a mismatch, a corrupt document, a wrong `version` — it falls back to a direct scan of every session file and atomically rebuilds the index (tmp + `os.replace`, the tmp file suffixed with the pid so two rebuilds cannot clobber each other). A session file rewritten **in place** does not move the directory's mtime, which is exactly why `save()` patches its own entry right after its own atomic replace, and why `clear()` drops its entry; `begin_turn` / `finish_turn` / `set_redirect` all go through `save()`, so they keep the index fresh without a rescan. Both updates are **best-effort**: a failed index write is swallowed and never fails the save, and a `save` made before any index exists leaves it absent for the next listing to build. On a 605-session store the cold scan took 10.38 s; the warm listing takes 1.89 ms. The listing still never calls `ensure_dirs()` — a read-only picker must not write.

### `computer-screens/<screen>-<YYYY-MM-DD-HH-MM-SS>.art`

One file per `Computer(action="screen")` capture. The format is owned by `tools/ascii_art.py` and is deliberately plain text so a capture stays readable (and re-renderable) after the screen is gone — a delegated role-mode run reads it, or you render it later with `miniouto computer show`.

```
#miniouto-screen-art v1
screen: browser
captured: 2026-07-23T10:34:12
source: 1280x720
grid: 100x28
cell: 6x6
mode: subcell-truecolor
--- art ---
█▛▀▊⡇█…           ← truecolour mode: ESC[38;2;r;g;b m / ESC[48;2;r;g;b m run-length SGR
                    pairs, one glyph per cell out of {█, BLOCK OCTANT,
                    BRAILLE} — see "The sub-cell glyph set" below
--- end ---
```

- The first line is the version marker; the meta lines are written in the canonical order `screen, captured, source, grid, cell, mode` (missing keys skipped, any extras appended alphabetically), so the same meta always produces a byte-identical file.
- `grid` is `<cols>x<rows>` and `cell` is the source-pixel size of ONE sub-pixel (box average, never point sampling). In `subcell-truecolor` a cell is a **2x4** pixel grid, so the sub-pixel grid is `2*cols` x `4*rows` and each sub-pixel covers `round(width / (2*cols))` x `round(height / (4*rows))` source pixels — `6x6` in the example above. The row count is **shared with half-block**: `rows = max(1, round(cols * height / width / 2.0))` (`ascii_art.subcell_rows`, identical to `render_halfblock`), so a 1280x720 capture at 100 cols is `grid: 100x28` in *both* modes. The `/ 2.0` is only the terminal cell's 1:2 aspect correction: the 2x4 sub-pixels inside a sub-cell are square, so one cell covers the same source rect either way and sub-cell art buys resolution *inside* the cell, never fewer rows.
- `mode` is `subcell-truecolor`, `halfblock-truecolor` (legacy, still parsed and rendered byte-identically by `render_halfblock`), or `ramp-plain`. In `ramp-plain` the body carries **no escape sequences at all**: each cell is one character of `RAMP = " .:-=+*#%@"`, indexed by Rec. 601 luma.
- `glyph` is **not** recorded in the meta. The chosen glyph family is visible only in the body bytes, and `miniouto computer show` needs nothing extra because the glyph families are self-describing from their codepoints.

#### The sub-cell glyph set (`subcell-truecolor`)

One terminal cell carries **eight** source pixels (2 wide x 4 tall — square sub-pixels, which is why the row count above is half-block's), so the renderer reduces each cell to two palette entries plus an 8-bit mask and lets the mask pick the glyph. The palette is a 2-means pass over the cell's box-averaged sub-cells, seeded on the **farthest pair** and refined by 3 Lloyd iterations; `fg` is the brighter entry (so dots read as highlights) and `bg` the darker one. Selection, per cell (`ascii_art._quantise_cell`):

| Condition | Glyph | Why |
|---|---|---|
| every sub-cell within `UNIFORM_SPREAD = 12.0` of the cell mean | `█` (U+2588), `fg = bg =` that mean | one colour, one glyph, valid in every font |
| mask is all-zero / all-one | ` ` / `█` | degenerate quantisation collapses to a blank or a solid cell |
| the two entries are at least `OCTANT_MIN_SEPARATION = 60.0` apart **and** every sub-cell is within `OCTANT_MAX_INTRA_ERROR = 24.0` of the entry it was assigned to | **BLOCK OCTANT** (U+1CD00…U+1CDE5, Unicode 16.0) | crisp solid sub-rectangles — flat panels, hard edges, borders |
| anything else (close tones, or intermediate tones inside the clusters) | **BRAILLE** (`U+2800 + mask`) | 8 halftone dots that optically blend the two colours — antialiased edges, gradients, text |

**The two families index their sub-cells differently, and that asymmetry is the sharp edge.** Unicode numbers a BLOCK OCTANT's digits **row-major** (`BLOCK OCTANT-<digits>`: `1,2` = top row left to right, `3,4` = second row, … `7,8` = bottom row), while the renderer's internal mask — which is *exactly* the braille mask — numbers sub-cells **column-major** (`bit i` = sub-cell `i`, left column rows 0-3 then right column rows 0-3, the braille dot order). `ascii_art._name_mask_to_internal` is the single permutation between them (`digit - 1 == row * 2 + col` maps to `bit == col * 4 + row`), and `_OCTANT_NAME_MASKS` was generated from Unicode 16.0 `UnicodeData.txt` and verified against the official chart. Both families read the **same** internal mask, so they are interchangeable and one mask drives both.

**Then contrast is enforced on the pair, after the glyph class is chosen** (`ascii_art._boost_pair`). 2-means minimises error, so a subtle cell lands on two nearly identical entries and its octant/braille mask becomes invisible — the dump reads as assorted coloured blocks. So every **patterned** cell's fg/bg pair is widened, **symmetrically about the cell mean**, until it spans at least

- `MIN_LUMA_DELTA = 40.0` on Rec. 601 luminance — the primary criterion, because brightness is what the eye separates glyph sub-shapes by, and
- `MIN_PAIR_DISTANCE = 50.0` of colour — a secondary guard so a pair that only moves in hue still reads as two colours.

The half vector `h = (fg - bg) / 2` is first scaled along **its own direction**, so the pair's hue is preserved, by at most `MAX_CONTRAST_BOOST = 2.0` (the chroma cap, so a noisy cell cannot explode); whatever luminance shortfall is left is bought along the **neutral axis** `(1,1,1)`, which is gamut bounded and therefore cannot be capped the same way. Both steps are clamped to the `[0, 255]` room around the mean. A pair that cannot reach the floor inside that clamp — pinned at black or white, or so noisy that any boost is an explosion — **collapses the cell to the mean and draws `█`**, because a smooth block beats visible noise. Uniform cells never change, and a cell whose mask is empty or full carries no pattern, so neither is boosted; an already-readable pair is returned untouched.

Unicode encodes only **230 of the 256 masks** as BLOCK OCTANT (blank, full, and shapes an older block glyph already draws are left out). Those 26 unencoded masks have no character in `OCTANT_GLYPHS`, so the cell **falls back to a braille pattern** — which is why the table above is a rule and not a table of 256 glyphs.

Font caveat: BLOCK OCTANT is Unicode 16.0, so a font or terminal predating it renders nothing (tofu) wherever an octant was chosen. The `Computer` tool's `glyph` parameter is the escape hatch — `glyph="braille"` forces dots everywhere (never worse than the old half-block), `glyph="octant"` forces blocks wherever a mask applies, and the default `glyph="mix"` runs the rule above. See `docs/tools.md`.

`art_to_plain` (what `miniouto computer show --plain` prints) handles both new families: each glyph's **coverage** is a popcount of its own mask over eight, and the cell's grey is the fg/bg pair blended by that fraction, so a braille or octant cell reads as the mid-tone it looks like on screen.
- The body is written **verbatim** between the sentinels `--- art ---` / `--- end ---`, SGR bytes and all, so `parse_art(build_art(meta, body))` round-trips. `parse_art` raises `ValueError` when the version marker or either sentinel is missing — a silently half-parsed art file would render as an empty screen, indistinguishable from a real blank one.
- Only the **preview** travels as a tool result (a `str` capped at ~3800 chars, at most 24 rows); the file holds the whole thing. That is what keeps `screen` usable where `screenshot` cannot be — see `docs/tools.md`.

### `<cwd>/.miniouto/summary/<session>/*.md`

Not harness state — the model's own words, but the layout is a pinned contract (`core/summary.py:SUMMARY_FORMAT_SPEC`, embedded verbatim in the summary request):

```
00-overview.md      (필수)
NN-<주제>.md        (선택, 여러 개 가능)
```

`00-overview.md` carries seven sections: `1. 배경과 목표 (Why)` / `2. 현재 상태 (What)` (changed file paths + core changes; where it stopped; blockers) / `3. 핵심 결정과 근거 (Decisions)` (the decision, the reason, and why not to reverse it) / `4. 다음 작업 (Next)` (executable steps, first action named) / `5. 주의사항과 검증 방법 (Gotchas & Verify)` / `6. 주요 파일 지도 (File map)` / `7. 원래 요청과 계약 (Brief & contract)` (the original request or delegation brief, plus the alarm-session / result-return contract).

The bar the request states: reading only this folder must be enough for the next session to continue. The history itself is **not** carried over — the documents are the whole hand-off.

### The two summary-lane inbox messages

Both are ordinary inbox messages (`kind="alarm"`), so they reach the model as user messages through the normal `BEFORE_LLM_CALL` drain and are recorded and replayed like any other alarm.

| Message | `source` | Header (verbatim) | Goes to |
|---|---|---|---|
| Summary request | `"context"` | `[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]` + `Context budget: {pct}% of this session's window is consumed ({used}/{window} tokens). Explicit summarization is required now.` | the session running out of context |
| Continuation | `"summary"` | `[SYSTEM ALARM - THIS IS NOT A USER MESSAGE]` + `New session opened from a summary — continue the previous work here.` | the NEW `cont-*` session, `meta={"from": <old session>}` |

### `style/<name>.md`

Plain Markdown. Top-level XML structure: one optional `<outo>` block (always the outo prompt) plus zero or more named role blocks (each `<tag>` is one role, selected by `miniouto chat "…" --style <style> --role <tag>` — the tag name IS the role name):

```markdown
<outo>
You are outo…
[main agent prompt]
</outo>

<editor>
You are an editor. Read the brief, edit the file, report back. …
[editor prompt]
</editor>

<file-picker>
You are a file picker. Locate the right files. Do not edit. …
[file-picker prompt]
</file-picker>
```

The `<outo>` tag is required (or the whole document is treated as the outo prompt). Each top-level `<name>...</name>` pair outside `<outo>` is one role body, used as that role's system prompt. A legacy `<subagent>...</subagent>` block becomes a role named `"subagent"`. **Zero named tags is legal** — it just means `--role` has nothing to select, and `--role` on a style with no match errors before the turn. The delegation surface itself does not depend on this: `Bash` is always registered, so delegated `chat` runs are reachable from the model in every style.

`storage.styles.parse_style(content) -> tuple[str, list[SubagentSpec]]` does the parsing. See `docs/styles.md` for full details.

## Module API reference

### `storage.paths`

| Symbol | Type | Purpose |
|---|---|---|
| `ROOT` | `Path` | `~/.miniouto` or `$MINIOUTO_HOME` |
| `PROVIDERS_FILE` | `Path` | `ROOT/providers.toml` |
| `SETTINGS_FILE` | `Path` | `ROOT/settings.toml` |
| `STYLE_DIR` | `Path` | `ROOT/style` |
| `STYLE_REPOS_FILE` | `Path` | `ROOT/style_repos.toml` (repo URLs recorded by `style add`) |
| `SESSION_DIR` | `Path` | `ROOT/sessions` |
| `SESSION_INDEX_FILE` | `Path` | `ROOT/sessions-index.json` — the derived session lister index (see `storage.sessions`). Not a `paths.py` constant: `owners/` is derived in `core/owner.py` as `paths.ROOT / "owners"` |
| `SUBAGENT_RESULTS_DIR` | `Path` | `ROOT/subagent-results` — where a finished delegated `chat` run writes its answer file |
| `LOG_DIR` | `Path` | `ROOT/logs` — one `failure-<session>.log` per session with a failed turn |
| `INBOX_DIR` | `Path` | `ROOT/inbox` — per-session cross-process message directories |
| `SPAWN_LOG_DIR` | `Path` | `ROOT/spawn-logs` — one `<id>.json` marker + `<id>.log` per detached `chat --bg` run |
| `COMPUTER_SCREENS_DIR` | `Path` | `ROOT/computer-screens` — `.art` captures written by the Computer tool's `screen` action |
| `ensure_dirs() -> None` | function | Create dirs + force-refresh bundled styles + seed the bundled per-style skills (written only when bytes differ; pruned to mirror the bundle — a skill or file the bundle no longer has is removed from that style's seeded root; best-effort) |
| `STYLE_SKILLS_DIR` | `Path` | `ROOT/skills` — seed target: `<style>-skills/skills/<skill>/SKILL.md` |
| `BUNDLED_STYLE_DIR` | `Path` | the in-package `default_style/` (styles + `skills/` bundles); `_RENAMED_BUNDLED_STYLES` maps the 0.8.1 renames `pro`→`coding-pro`, `ultra`→`coding-ultra` |
| `BUNDLED_SKILLS_DIR` | `Path` | `BUNDLED_STYLE_DIR/skills` — source of the per-style skill bundles (`<style>/<skill>/…`) |
| `_seed_bundled_skills()` | function | maps every `BUNDLED_SKILLS_DIR/<style>/<skill>/…` onto `STYLE_SKILLS_DIR/<style>-skills/skills/<skill>/…`; no-op when the bundle dir is missing |
| `_sync_skill_dir(src_dir, dest_dir)` | function | copies each file under `src_dir` into `dest_dir` when absent or byte-different; never deletes extras; swallows `OSError` per file |

### `storage.providers`

Module-level constants:

```python
SOURCE_CUSTOM     = "custom"      # manual provider (provider custom add)
SOURCE_LMA        = "lma"         # LEGACY catalog records; read-only, no lma requests are made
SOURCE_MODELSLIST = "modelslist"  # catalog provider (provider add)
VALID_SOURCES     = (SOURCE_CUSTOM, SOURCE_LMA, SOURCE_MODELSLIST)
```

```python
@dataclass
class Provider:
    name: str
    api_format: str = "openai"      # validated against core.providers.SUPPORTED_FORMATS
    base_url: str = ""
    api_key: str = ""
    default_model: str = ""
    source: str = SOURCE_CUSTOM     # one of SOURCE_CUSTOM | SOURCE_LMA | SOURCE_MODELSLIST
    catalog_dialect: str = ""       # selected modelslist format id; empty = native/custom
    max_context_window: int | None = None   # TUI-only override of default_model's context window
    max_output_tokens: int | None = None    # TUI-only override of default_model's max output tokens
    extra: dict[str, Any] = field(default_factory=dict)
```

`is_catalog_source(source)` is true for `SOURCE_MODELSLIST` and the legacy `SOURCE_LMA`; it decides whether the TUI shows the catalog `Compatibility` row (and, for `SOURCE_CUSTOM`, the `Caps` row instead). The popup's `Model` row is the same flow for every source — it tries the catalog model list and falls back to a free-text id. See `docs/modelslist.md`. Invalid `source` values on load are coerced back to `SOURCE_CUSTOM`.

`max_context_window` / `max_output_tokens` are written only by the TUI custom-model editor and read only by `core/context.py`. When set, they win over anything modelslist reports for the model. Both default to `None` (omitted on write). Non-positive or garbage values loaded from disk are coerced back to `None` by `_coerce_positive_int`. See `docs/modelslist.md` for the full precedence ladder.

| Function | Returns | Notes |
|---|---|---|
| `load_all()` | `dict[str, Provider]` | keyed by name (top-level TOML tables) |
| `get(name)` | `Provider \| None` | |
| `upsert(provider)` | `None` | overwrites by name |
| `remove(name)` | `bool` | True if a row was deleted |
| `Provider.to_dict()` | `dict` | drops `None`/`{}`/`""` |
| `Provider.from_dict(name, data)` | `Provider` | unknown keys → `extra`; invalid `source` → `SOURCE_CUSTOM` |

### `storage.settings`

```python
@dataclass
class Settings:
    provider: str = ""
    model: str = ""           # the outo model — written WITH provider/reasoning as one pair
    reasoning: str = ""       # the outo reasoning effort — same pair
    style: str = "default"
    session: str = "default"
    theme: str = "miniouto"    # TUI theme name (cli/tui/theme.py:MINIOUTO_THEME)
    subagent_provider: str = ""
    subagent_model: str = ""
    subagent_reasoning: str = ""
```

| Function | Returns | Notes |
|---|---|---|
| `load()` | `Settings` | returns defaults if file is missing |
| `save(settings)` | `None` | atomic via `tomli_w` |
| `update(**kwargs)` | `Settings` | load → merge → save → return merged |
| `Settings.to_dict()` | `dict` | drops `None`/`""` |
| `Settings.merge(overrides)` | `Settings` | non-empty/non-None override values win |

These keys are the **global default** tier of the resolution chain — see `session-config/<session>.toml` above for the pin tier and `docs/core.md` § `resolve_runtime_from_settings` for the whole order.

### `storage.session_config`

The per-session provider pin (`session-config/<session>.toml`). Imported directly as `session_config` — it is not in `storage/__init__.py`'s `__all__`.

```python
FIELDS = ("provider", "model", "reasoning",
          "subagent_provider", "subagent_model", "subagent_reasoning")

@dataclass(frozen=True)
class ProviderConfig:            # six keys; "" = follow the global default at read time
    provider: str = ""
    model: str = ""
    reasoning: str = ""
    subagent_provider: str = ""
    subagent_model: str = ""
    subagent_reasoning: str = ""
```

| Function | Returns | Notes |
|---|---|---|
| `path_for(session)` | `Path` | `SESSION_CONFIG_DIR / f"{session}.toml"` |
| `read(session)` | `ProviderConfig \| None` | `None` when there is no pin — or when the file is corrupt (treated as absent, never raised over) |
| `effective(session, *, default=callable)` | `ProviderConfig` | the stored pin as-is; with no pin, **writes** `default()` as the pin and returns it (freeze at first use) |
| `set_fields(session, **fields)` | `ProviderConfig` | merge; `""` clears that one key; keys outside `FIELDS` are ignored; a provider named without a model is completed from that provider's own record |
| `seed_from(new, source)` | `None` | copy-if-absent; a no-op when the names match or either side has no pin |
| `clear(session)` | `None` | unlink; the session follows the global default again |
| `ProviderConfig.as_dict()` | `dict` | drops empty keys (the on-disk shape) |

### `storage.sessions`

```python
SCHEMA_VERSION = 2
INDEX_VERSION = 1     # sessions-index.json — the DERIVED lister index (see below), not the session schema

@dataclass
class TurnRecord:                # one user→assistant exchange + its loop events
    user: str
    assistant: str = ""
    events: list[dict[str, Any]] = field(default_factory=list)   # LoopEvent dicts
    ts: str = ""                 # auto-filled with UTC ISO seconds + "Z"
    status: str = "done"         # "running" | "done" | "interrupted"

@dataclass
class SessionData:
    name: str
    history: list[dict[str, Any]] = field(default_factory=list)  # coreouto Message dumps
    turns: list[TurnRecord] = field(default_factory=list)
    cwd: str = ""                 # launch directory, stamped once by begin_turn
    redirect_to: str = ""         # session continuing this one after a summary hand-off
```

| Function | Returns | Notes |
|---|---|---|
| `path_for(name)` | `Path` | |
| `load(name)` | `SessionData` | empty on missing/corrupt; migrates v1 files on the fly |
| `save(name, data)` | `None` | full envelope rewrite, **atomic** (tmp file + `os.replace`) so a force-kill mid-write never leaves torn JSON. Right after the replace it patches that session's entry in `sessions-index.json` (best-effort — a failed index write never fails the save). `begin_turn` / `finish_turn` / `set_redirect` all go through here, so they keep the index fresh too |
| `begin_turn(name, prompt)` | `None` | append a `status="running"` turn; reaps any stale running turn (dead writer) to `"interrupted"` first; stamps `SessionData.cwd` from `INVOCATION_CWD` **only if it is still empty** |
| `update_turn_events(name, events)` | `None` | rewrite the running turn's events — called on nearly every loop event (throttled in `core/chat.py`) |
| `update_history(name, history)` | `None` | persist a sanitized mid-loop history snapshot for crash resumption |
| `prune_turn_events(name, msg_refs)` | `int` | drop the recorded events carrying any of those `msg_ref`s, sweeping **every** turn (a repair can cut a message from an earlier turn of a resumed session, whose events live only in the file); returns how many went, and saves only when something was removed |
| `finish_turn(name, *, prompt, assistant, status, events, history)` | `None` | stamp the running turn `"done"`/`"interrupted"`; `history=None` keeps the on-disk (incrementally persisted) transcript. `core/chat.py` passes the sanitized live transcript for a turn that ended without a `Response` (stop, failure, `KeyboardInterrupt`), so what the model was last sent is kept; on success it is the authoritative `Response.messages` rewrite |
| `create(name)` | `None` | touch an empty session (no-op if the file exists) |
| `clear(name)` | `None` | deletes the file, then drops its entry from the index (best-effort) |
| `list_sessions()` | `list[str]` | sorted by name |
| `list_sessions_by_mtime()` | `list[str]` | most recently written first (TUI picker order) |
| `list_sessions_with_meta()` | `list[(str, str, float)]` | `(name, cwd, mtime)`, mtime-descending. Served from the derived `sessions-index.json` when it matches `sessions/` — same `dir_mtime_ns` AND the same number of `*.json` files — otherwise a direct scan of the session files that rebuilds the index (missing, stale, corrupt or wrong `version`). Never calls `load()` or `ensure_dirs()`, because `load()` calls `ensure_dirs()` and would force-write the six bundled style files — a read-only picker must never write. Missing / unreadable / unparseable files yield `("", 0.0)`. See [`sessions-index.json`](#sessions-indexjson) |
| `_read_index()` | `tuple[dict, int] \| None` | Parse the index; `None` when missing, corrupt, or `version` is not `INDEX_VERSION` |
| `_write_index(entries, dir_mtime_ns)` | `None` | Atomic index write (tmp suffixed with the pid + `os.replace`); failures are swallowed |
| `_rebuild_index(dir_mtime_ns)` | `dict` | Full scan of `sessions/*.json` (`_scan_session_file` per file) that refreshes the index; stamped with the `dir_mtime_ns` sampled *before* the scan |
| `_update_index_entry(name, data, path)` / `_remove_index_entry(name)` | `None` | The two incremental edits, called from `save()` / `clear()`; both no-ops when no valid index exists yet |
| `set_redirect(name, target) -> bool` | `bool` | stamp `redirect_to` on an existing session (False for a missing session or a self-reference; an empty target clears); also `_forward_inbox` — move the session's pending inbox files to the target so a pre-hand-off alarm is not stranded |
| `resolve_redirect(name) -> (str, list[str])` | `(final, chain)` | follow `redirect_to` links to the final session; the chain names every hop from `name`; stops at a cycle / self-reference / missing successor / `REDIRECT_MAX_CHAIN = 64` |
| `redirect_chain(name)` | `list[str]` | the chain half of `resolve_redirect`, for redirect notices |

**Turn lifecycle / crash safety:** `core/chat.py` calls `begin_turn` before the loop starts, rewrites the running turn's `events` as they stream in, snapshots the sanitized live history at every outo iteration (`update_history`), and calls `finish_turn` at the end. A turn that ends WITHOUT a `Response` — a user stop, a repetition stop, a failure, or a `KeyboardInterrupt` (the TUI stops its chat child with SIGINT) — additionally persists the sanitized transcript the model was last sent (the live list captured at `BEFORE_LLM_CALL`; the prompt folded into the loaded history when no LLM call was reached), so a message the inbox hook drained after the last snapshot, and the turn's own prompt when no iteration completed, are not lost. A `KeyboardInterrupt` stops the still-running turn first (cancel event, cancel the turn future, bounded 2 s wait) and the persister then refuses late history writes. A message still queued at the interruption stays queued, unless the loop had already reached the drain that takes it — in which case that message is in the persisted transcript, not lost. Because such a transcript can end in a user message, the next turn's prompt is folded into it rather than appended. A turn still marked `"running"` on disk therefore means the process was force-killed mid-turn — the TUI renders it with an explicit "turn interrupted" marker instead of a (nonexistent) final answer, and the persisted partial history lets `--continue` resume from real progress.

`TurnRecord.to_dict()` omits an empty `events` list and a `"done"` status; `from_dict` ignores unknown keys and coerces garbage to defaults.

### `storage.styles`

| Function | Returns | Notes |
|---|---|---|
| `list_styles()` | `list[str]` | sorted filenames without `.md` |
| `read(name)` | `str \| None` | |
| `path_for(name)` | `Path` | |
| `write(name, content, *, overwrite=False)` | `Path` | no-op (returns existing path) if target exists and `overwrite=False` — does **not** raise. (This is the *style* `write`, distinct from the `tools/write.py` "refuses overwrite" tool.) |
| `add_from_repo(repo_url, *, name_override=None)` | `list[str]` | names added/updated; also records the repo URL via `record_repo` so `style update` can re-fetch it |
| `record_repo(repo_url)` | `None` | append URL to `style_repos.toml` (deduped, ordered) |
| `list_repos()` | `list[str]` | recorded repo URLs from `style_repos.toml` (`[]` if absent/malformed) |
| `builtin_default()` | `str` | seeds `~/.miniouto/style/default.md` from the bundled copy if absent, then returns its **text content** (or `""` if neither exists). Despite the legacy docstring, it returns content — not a path. |
| `write_default_style(content)` | `None` | writes `default.md` only if absent |
| `parse_style(content)` | `tuple[str, list[SubagentSpec]]` | `(outo, [SubagentSpec...])`; missing `<outo>` → whole document; top-level `<name>...</name>` → one role spec per tag |

`add_from_repo` accepts GitHub URLs (`https://github.com/owner/repo`), GitLab URLs, or any URL whose directory listing exposes `<a href="*.md">` links. Internally dispatches to:
- `_fetch_github_tree(parsed)` — GitHub Contents API for `/style-md/`.
- `_fetch_gitlab_tree(parsed)` — GitLab Repository Tree API + raw file API.
- `_fetch_raw_index(url)` — fallback HTML directory-listing parser.

The fetcher tries three candidate URL suffixes (`/style-md/`, `/tree/main/style-md/`, `/tree/master/style-md/`) and uses the first that returns files; GitHub/GitLab path components beyond owner/repo/branch are ignored, so passing a full `https://github.com/owner/repo/tree/main/style-md` URL also works.

### `storage.skills`

See `docs/skills.md` for the full schema. Lives outside `~/.miniouto/`, in `./skills/<name>/SKILL.md` (project-local, default-listed first) or `~/.agents/skills/<name>/SKILL.md`; `list_skills(directory)` accepts any other root a style names. The bundled per-style skills under `~/.miniouto/skills/<style>-skills/skills/` are **not** part of these defaults — they are seeded by `storage.paths.ensure_dirs()` (not by this module) and reach the catalog only when a style body names the root — `{skills:{miniouto-home}/skills/<style>-skills/skills}`, where `{miniouto-home}` expands to `str(storage_paths.ROOT)` at call time; `core/runtime.py:_resolve_skill_roots(arg)` adds nothing on its own. `list_skills(None)` does not see them; `bundled_roots(style=None)` lists them (that style's bundle first, then the rest alphabetically) and `get_skill(name, *, style=None)` searches **bundle → project → global**, which is what `miniouto skill show` relies on.

### `storage.toml_io`

| Function | Returns | Notes |
|---|---|---|
| `load(path)` | `dict[str, Any]` | returns `{}` if file missing |
| `save(path, data)` | `None` | creates parent dirs; uses `tomli_w` |

Tiny wrapper around stdlib `tomllib` + `tomli_w`. Kept separate so unit tests can patch it.

## Override via env

`MINIOUTO_HOME=/some/path miniouto status` will read `/some/path/settings.toml`, `/some/path/providers.toml`, etc., and write to the same tree. The bundled-style seeding still happens on first run (so a fresh `$MINIOUTO_HOME` gets the same defaults as a fresh `~/.miniouto/`) — including the bundled per-style skills, which land under `/some/path/skills/`.

This is the recommended way to test config changes without polluting your real home directory.
