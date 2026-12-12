"""
pcbx.envelope - the ONE JSON document a command prints on stdout (swarm/INTERFACES.md sections 0 and C; F6-4, C-007).

    {"ok": true, "command": "area blocks", "version": "0.1.0", "exit_code": 0,
     "result": {...} | null, "warnings": ["..."], "errors": [{"code": "input", "message": "..."}]}

    return envelope.emit("area blocks", result={...})                                  # prints it, returns 0
    return envelope.emit("area define", errors=[envelope.error("input", "no sheet /Power/")])      # ok false, returns 2
    document = envelope.build("tune groups", result=[...], warnings=["..."])           # the dict alone, nothing printed

THE DOCUMENT IS ALL THAT STANDS ON STDOUT: one line of UTF-8 JSON, the keys in the order above, and a line end.
Logs, progress and tracebacks go to stderr or to files. No clock and nothing of the machine is put into it: the same
result gives the same bytes.

`ok` is true exactly when the exit code is 0. THE EXIT CODE (pcbx.run's, INTERFACES 3) is the first error's:

    code of the error    exit   meaning
    (no error)           0      done: nothing open, gate passed
    "open"               1      done with open connections or failed checks - `result` is there
    "input", "usage"     2      the input (or the command line) cannot be used
    "refused"            3      refused by the hard-rule gate
    "bug"                4      internal error
    "no_outline"         5      no closed board outline on Edge.Cuts: nothing was placed
    any other code       4      an error nobody gave a code is a bug

A command may give `exit_code=` itself (0 to 5); `ok` follows it.

EXACTLY ONE, WHATEVER THE COMMAND DOES - `with envelope.one_document("area blocks") as slot:` (pcbx.cli holds every
v2 command in it): what the command prints to stdout meanwhile goes to stderr instead; `emit` inside it keeps the
document until the block ends; a command that emits nothing, emits twice, raises or leaves by itself still leaves
exactly one document (an error of code "bug", "input" or "usage" - the traceback on stderr). `slot.exit_code` is the
command's exit code. The command line is read BEFORE the block: `--help` prints its text as ever.
"""
from __future__ import annotations

import json
import sys
import traceback
from pathlib import PurePath
from typing import Iterable, Optional

from . import __version__

KEYS = ("ok", "command", "version", "exit_code", "result", "warnings", "errors")
EXIT_OF = {"open": 1, "input": 2, "usage": 2, "refused": 3, "bug": 4, "no_outline": 5}
EXIT_BUG = 4
EXIT_CODES = (0, 1, 2, 3, 4, 5)

_slot = None                    # the `one_document` block that is open in this process, if any


class EnvelopeError(RuntimeError):
    """A command broke the rule of the one document (it emitted twice): a bug of that command."""


def error(code: str, message: str, **more) -> dict:
    """One entry of `errors`: {"code", "message"} and whatever else names the place (`net=`, `part=`, `file=` ...)."""
    return dict({"code": str(code), "message": str(message)}, **more)


def _plain(value):
    """What json cannot write: a path as its text, a set sorted, anything else as its text (never a failure here)."""
    if isinstance(value, PurePath):
        return str(value)
    if isinstance(value, (set, frozenset)):
        return sorted(value, key=str)
    if hasattr(value, "tolist"):                         # numpy numbers and arrays
        return value.tolist()
    return str(value)


def build(command: str, result=None, warnings: Iterable = (), errors: Iterable = (), exit_code: Optional[int] = None) -> dict:
    """The document as a dict (see the module text). An error that is no dict becomes {"code": "bug", "message": its text}."""
    listed = []
    for entry in errors or ():
        if isinstance(entry, dict) and "code" in entry and "message" in entry:
            listed.append(dict(entry, code=str(entry["code"]), message=str(entry["message"])))
        else:
            listed.append(error("bug", str(entry)))
    if exit_code is None:
        exit_code = EXIT_OF.get(listed[0]["code"], EXIT_BUG) if listed else 0
    if exit_code not in EXIT_CODES:
        raise ValueError(f"an exit code of pcbx is one of {EXIT_CODES}, not {exit_code!r}")
    return {"ok": exit_code == 0, "command": str(command), "version": __version__, "exit_code": int(exit_code),
            "result": result, "warnings": [str(text) for text in warnings or ()], "errors": listed}


def dumps(document: dict) -> str:
    """The document as its one line (UTF-8 text, no line end)."""
    return json.dumps(document, ensure_ascii=False, default=_plain, separators=(", ", ": "))


def _write(document: dict, stream=None) -> None:
    stream = stream if stream is not None else sys.stdout
    line = dumps(document) + "\n"
    raw = getattr(stream, "buffer", None)
    if raw is not None:                                  # bytes: the console's own encoding never garbles a net name
        stream.flush()
        raw.write(line.encode("utf-8"))
        raw.flush()
    else:
        stream.write(line)
        stream.flush()


def emit(command: str, result=None, warnings: Iterable = (), errors: Iterable = (), exit_code: Optional[int] = None) -> int:
    """Print the ONE document of a command on stdout -> its exit code. Inside `one_document` the document is kept and
    printed when the block ends; a second `emit` there raises EnvelopeError."""
    document = build(command, result, warnings, errors, exit_code)
    if _slot is not None:
        if _slot.document is not None:
            raise EnvelopeError(f"`{command}` emitted a second document (the first was of `{_slot.document['command']}`)")
        _slot.document = document
    else:
        _write(document)
    return document["exit_code"]


class one_document:
    """`with one_document(command) as slot:` - exactly one document on stdout for what happens inside (module text).
    `input_errors`: exception types that mean "the input cannot be used" (exit 2) and need no traceback."""

    def __init__(self, command: str, input_errors: tuple = ()):
        self.command = command
        self.input_errors = tuple(input_errors)
        self.document: Optional[dict] = None
        self.exit_code = EXIT_BUG
        self._stdout = None
        self._outer = None

    def __enter__(self) -> "one_document":
        global _slot
        self._outer, _slot = _slot, self
        self._stdout, sys.stdout = sys.stdout, sys.stderr            # a stray print never reaches stdout
        return self

    def __exit__(self, kind, raised, trace) -> bool:
        global _slot
        sys.stdout, _slot = self._stdout, self._outer
        if raised is not None and not isinstance(raised, (Exception, SystemExit)):
            return False                                             # KeyboardInterrupt and its kind go on: nothing is printed
        if raised is None:
            if self.document is None:
                self.document = build(self.command, errors=[error("bug", f"`{self.command}` printed no result document")])
        elif isinstance(raised, SystemExit):                         # the command left by itself: its document stands
            if self.document is None:
                self.document = build(self.command, errors=[error(
                    "usage" if raised.code == 2 else "bug",
                    f"`{self.command}` left with exit code {raised.code!r} and no result document")])
        elif self.input_errors and isinstance(raised, self.input_errors):
            self.document = build(self.command, errors=[error("input", str(raised))])
        else:                                                        # also a second `emit` (EnvelopeError)
            traceback.print_exception(kind, raised, trace, file=sys.stderr)
            self.document = build(self.command, errors=[error("bug", f"{kind.__name__}: {raised}")])
        self.exit_code = self.document["exit_code"]
        _write(self.document, self._stdout)
        return True
