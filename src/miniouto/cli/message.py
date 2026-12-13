"""Cross-process message insertion: the CLI side of `core/inbox.py`.

A live session (a TUI, or a one-shot `chat` chain still following background
runs) is drained by its own process; anything external — a script, a human,
a detached `miniouto chat --bg` run — writes into the same session inbox from
here.
The inbox owns the file format; this module only chooses *what* to write.
"""

from __future__ import annotations

import json
import sys
from typing import Annotated

import typer
from rich.console import Console

from ..core import inbox, wake
from ..storage import settings as settings_store
from ._yaml import print_yaml

app = typer.Typer(help="Insert and inspect pending session messages.")
console = Console()
# Human-facing notices go to stderr: stdout's single line is the message id, a
# wrapper's data lane.
console_err = Console(stderr=True)


def _fail(message: str) -> typer.Exit:
    console.print(f"[red]✗[/red] {message}")
    return typer.Exit(code=1)


def _session_or_default(session: str | None) -> str:
    """`--session`, else `settings.session`; empty is an error, never a guess."""

    name = session or settings_store.load().session
    if not name:
        raise _fail(
            "No session: pass --session NAME, or set one with `miniouto chat --name NAME`."
        )
    return name


@app.command("insert")
def insert_cmd(
    text: Annotated[
        list[str] | None,
        typer.Argument(help="Message text. Words are joined with single spaces."),
    ] = None,
    session: str = typer.Option(..., "--session", help="Session whose inbox receives the message."),
    kind: str = typer.Option(
        inbox.USER_KIND, "--kind", help="alarm (system announcement) or user (interjection)."
    ),
    source: str = typer.Option("cli", "--source", help="Free-form origin label stored with the message."),
    stdin: bool = typer.Option(False, "--stdin", help="Read the text from stdin instead of TEXT."),
) -> None:
    """Insert one message into a session's inbox."""

    if stdin and text:
        raise _fail("Pass either TEXT or --stdin, not both.")
    if not stdin and not text:
        raise _fail("Pass message text, or --stdin to read it from standard input.")

    body = sys.stdin.read() if stdin else " ".join(text or [])
    if not body.strip():
        raise _fail("Message text must not be empty or whitespace-only.")

    try:
        message_id = inbox.insert(session, body, kind=kind, source=source)
    except ValueError as exc:
        raise _fail(str(exc)) from exc
    console.print(message_id)
    # The message is on disk; whether anybody READS it is the wake's business.
    # A TUI interjection is the one exception: the TUI owns its session and
    # its own poll delivers, so a wake run here would race that poll for the
    # same message.
    if not (kind == inbox.USER_KIND and source == _TUI_SOURCE):
        _ensure_wake_announcing(session)


# How the TUI labels the interjections it inserts (`cli/tui/app.py`).
_TUI_SOURCE = "tui"


def _ensure_wake_announcing(session: str) -> None:
    """`wake.ensure_wake` for `session`, reporting a spawned run on stdout.

    The id printed above is the command's one machine-readable line, so the
    wake notice goes to stderr: a wrapper parsing `insert`'s output must never
    read a human sentence where it expects an id.
    """

    job_id = wake.ensure_wake(session)
    if job_id is not None:
        console_err.print(f"Wake → session '{session}' (no live owner; spawned {job_id})")


@app.command("list")
def list_cmd(
    session: str | None = typer.Option(None, "--session", help="Session to inspect. Defaults to settings.session."),
) -> None:
    """Show the messages still waiting in a session's inbox, as YAML.

    Always a full document (`messages: []` when the inbox is empty, exit 0),
    so a poll loop's emptiness test is `messages == []`, not a text match.
    """

    name = _session_or_default(session)
    messages = [
        {
            "id": message["id"],
            "ts": message["ts"],
            "kind": message["kind"],
            "source": message["source"],
            "text": message["text"],
        }
        for message in _peek(name)
    ]
    print_yaml({"session": name, "messages": messages})


@app.command("clear")
def clear_cmd(
    session: str | None = typer.Option(None, "--session", help="Session to drain. Defaults to settings.session."),
    yes: bool = typer.Option(False, "--yes", help="Skip the confirmation prompt."),
) -> None:
    """Discard every pending message of a session."""

    name = _session_or_default(session)
    count = inbox.pending_count(name)
    if count == 0:
        console.print("[dim]no pending messages[/dim]")
        return
    if not yes:
        typer.confirm(f"Discard {count} message(s) from session '{name}'?", abort=True)
    inbox.drain(name)
    console.print(f"[green]✓[/green] Discarded {count} message(s) from session '{name}'.")


def _peek(session: str) -> list[dict[str, str]]:
    """Read the inbox WITHOUT consuming it, oldest first.

    `inbox.drain` is the delivery primitive — it unlinks. A `list` must not
    deliver, so this reads the same payload keys out of the same directory and
    rewrites nothing; `insert` stays the only writer.
    """

    directory = inbox.inbox_dir(session)
    if not directory.is_dir():
        return []
    rows: list[dict[str, str]] = []
    for path in directory.glob("*.json"):
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
            rows.append(
                {
                    "id": path.stem,
                    "kind": str(payload["kind"]),
                    "text": str(payload["text"]),
                    "ts": str(payload["ts"]),
                    "source": str(payload["source"]),
                }
            )
        except (OSError, ValueError, KeyError, TypeError):
            continue  # corrupt content is the drainer's problem, never the lister's
    rows.sort(key=lambda row: row["id"])
    return rows
