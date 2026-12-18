#!/usr/bin/env python3
"""Codex CLI notify adapter. The shared reader lives beside this file."""
from contextlib import closing
import importlib.util
import json
import os
from pathlib import Path
import re
import socket
import sqlite3
import sys
import time

spec = importlib.util.spec_from_file_location(
    "read_summary", os.path.join(os.path.dirname(__file__), "read-summary.py"))
reader = importlib.util.module_from_spec(spec)
spec.loader.exec_module(reader)


def thread_info(thread):
    """Return (name, temporary). A saved but unnamed conversation has a row."""
    if not isinstance(thread, str) or not thread:
        return None, False
    home = Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex")
    # Read-only: a missing/newer database must not create one or break speech.
    try:
        uri = (home / "state_5.sqlite").as_uri() + "?mode=ro"
        with closing(sqlite3.connect(uri, uri=True, timeout=0.2)) as db:
            row = db.execute("SELECT name FROM threads WHERE id = ?", (thread,)).fetchone()
        name = row[0] if row and isinstance(row[0], str) and row[0].strip() else None
        return name, row is None
    except (OSError, ValueError, sqlite3.Error):
        return None, False  # No proof it is temporary. Keep reading normal replies.


def generated_text(raw):
    """Only for temporary Codex tasks. Empty silences a title, None keeps ordinary text."""
    try:
        obj = json.loads(raw)
    except (ValueError, RecursionError):
        return None
    if not isinstance(obj, dict):
        return None
    if obj.keys() == {"title"} and isinstance(obj["title"], str):
        return ""
    if obj.keys() not in ({"summary", "next_action"}, {"summary", "nextaction"}):
        return None
    summary, step = obj["summary"], obj.get("next_action", obj.get("nextaction"))
    if not isinstance(summary, str) or not (step is None or isinstance(step, str)):
        return None
    return summary.strip() + ("\n\nNext: " + step.strip() if step and step.strip() else "")


def shows_recap(screen, recap):
    """Match the last complete Codex recap block, including its optional next step."""
    if not isinstance(screen, str):
        return False
    blocks = re.split(r"(?m)^[ \t]*↳ Recap:[ \t]*", screen)
    if len(blocks) < 2:
        return False
    block = re.split(r"\n[ \t]*\n", blocks[-1], maxsplit=1)[0]
    return block.split() == recap.split()


def agent_panes():
    """Read the same private socket used by SpeakHUD's Reveal and Reply."""
    path = Path.home() / "Library/Application Support/AgentTerminal/link.sock"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as connection:
        connection.settimeout(0.3)
        connection.connect(str(path))
        connection.sendall(b'{"op":"survey"}\n')
        data = bytearray()
        while not data.endswith(b"\n"):
            chunk = connection.recv(65536)
            if not chunk or len(data) + len(chunk) > 4 * 1024 * 1024:
                return []
            data.extend(chunk)
        reply = json.loads(data)
        return reply.get("panes", []) if isinstance(reply, dict) and reply.get("ok") else []


def matches_pane(pane, folder, name, recap):
    if not isinstance(pane, dict):
        return False
    title, session = pane.get("name"), pane.get("session")
    if not isinstance(title, str) or not isinstance(session, str) or not re.fullmatch(
            r"A6E47E00-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}", session):
        return False
    # Codex prefixes its OSC title with a braille spinner while working.
    title = re.sub(r"^[\u2800-\u28ff]\s+", "", title)
    if recap:
        same_folder = title == folder or title.endswith(" | " + folder)
        return same_folder and shows_recap(pane.get("screen"), recap)
    # Until Codex names a thread, its pane's title is only the folder.
    return title == (name + " | " + folder if name else folder)


def terminal_origin(name, cwd, inherited, recap=None):
    """A shared Codex daemon inherits the FIRST TUI's terminal, not this one's.

    Direct CLI hooks still have a tty and can use their own ancestry. A detached
    hook matches the thread's name and folder against Agent Terminal's live OSC
    window titles, whichever terminal happened to start the daemon. Only ordinary
    replies can fall back to an iTerm2 daemon's origin. Recaps need a visible match.
    Never choose between duplicate names. No terminal contents are persisted.
    """
    if inherited.get("tty"):
        return inherited
    fallback = {} if recap or inherited.get("term") == "AgentTerminal" else inherited
    folder = os.path.basename(cwd.rstrip("/")) or "/"
    try:
        # The temporary task has no pane. Give the original TUI time to draw
        # the recap. Never fall back to a bare folder for these notifications.
        for delay in ((0.05, 0.1, 0.25) if recap else (0,)):
            if delay:
                time.sleep(delay)
            matches = [p for p in agent_panes() if matches_pane(p, folder, name, recap)]
            if matches:
                break
        if len(matches) == 1:
            origin = {"term": "AgentTerminal", "session": matches[0]["session"].upper()}
            color = matches[0].get("color")
            if isinstance(color, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", color):
                origin["color"] = color
            return origin
    except (OSError, ValueError, TypeError):
        pass
    return fallback


def main():
    try:
        data = json.loads(sys.argv[1])
    except (IndexError, ValueError):
        return
    if not isinstance(data, dict) or data.get("type") != "agent-turn-complete":
        return
    # Some clients share Codex's user config. Speak only for the CLI; older CLI
    # notifications have no client field.
    if data.get("client") not in (None, "codex-tui"):
        return
    raw = data.get("last-assistant-message")
    if not isinstance(raw, str) or not raw.strip():
        return
    thread = data.get("thread-id")
    name, temporary = thread_info(thread)
    recap = generated_text(raw) if temporary else None
    if recap == "":
        return
    if recap:
        raw = recap
    text, fences = reader.marked(raw)
    text, spans, anchors = reader.unmark(text)
    if not text:
        return
    cwd = data.get("cwd") if isinstance(data.get("cwd"), str) else ""
    try:
        clickable = reader.links(text, spans, cwd)
        shown = reader.blocks(anchors, fences, cwd)
    except Exception as error:
        print(f"speakhud: could not mark Codex links ({error})", file=sys.stderr)
        clickable, shown = [], []
    source = "Codex · " + (os.path.basename(cwd.rstrip("/")) or "CLI")
    # No thread id means no coalescing: never merge unrelated unknown sessions.
    key = "codex:" + thread if isinstance(thread, str) and thread else ""
    where = terminal_origin(name, cwd, reader.origin(), recap)
    if recap and not where:
        return  # No unique destination. Leave the actual reply available for Reread.
    if reader.agent_running():
        try:
            # No reply="prompt": voice/phone replies currently recognize Claude's
            # prompt only. A Codex turn must never opt into that input path.
            reader.enqueue(text, source, key, where, clickable, cwd, shown)
            return
        except OSError as error:
            print(f"speakhud: could not queue Codex turn ({error})", file=sys.stderr)
    reader.speak_directly(text, source, where,
                          hud=os.path.join(os.path.dirname(__file__), "speak-hud"))


if __name__ == "__main__":
    main()
