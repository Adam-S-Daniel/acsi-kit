"""Whether an arm OPENED the skill under test.

A with-skill arm that never loads its one skill measures nothing about it, so
every trial summary records `skill_opened`: `{"opened", "how", "reason"}`.
Opened means a tool call that loads the skill: a `Skill` call naming it, or a
`Read` (or a shell reader such as `cat`) of its installed SKILL.md. A call
that ended in an error loaded nothing.

`opened` is true, false or null. Null means it cannot be told, with `reason`
saying why, and is never written as false.
"""

from __future__ import annotations

from collections.abc import Iterator
import fnmatch
import os
from pathlib import Path
import shlex

HOW = ("skill-tool", "read")
#: Why `opened` is null.
REASONS = (
    "no_skill_under_test",  # a guidance fixture
    "not_offered",          # the arm was not given the skill
    "no_transcript",        # no agent result, or no message array of its calls
    "prompt_invokes_skill",  # the CLI injects a `/skill` prompt's body itself
    "unresolved_command",   # a shell command that may have read it
)
#: Shell commands that print a file's content.
_READERS = frozenset({"cat", "sed", "head", "tail", "less", "more", "nl", "bat", "awk"})
#: Text that makes a command's file arguments unreadable from its source.
_INDIRECT = ("$", "`", "xargs", "-exec", " -c ", "<<")


def unknown(reason: str) -> dict:
    return {"opened": None, "how": None, "reason": reason}


def _calls(messages: list) -> Iterator[tuple]:
    """(tool name, input) of every tool call that did not end in an error."""
    blocks = [block
              for turn in messages for message in turn if isinstance(message, dict)
              and isinstance(message.get("message"), dict)
              and isinstance(message["message"].get("content"), list)
              for block in message["message"]["content"] if isinstance(block, dict)]
    failed = {b.get("tool_use_id") for b in blocks
              if b.get("type") == "tool_result" and b.get("is_error") is True}
    for block in blocks:
        if (block.get("type") == "tool_use" and isinstance(block.get("input"), dict)
                and block.get("id") not in failed):
            yield block.get("name"), block["input"]


def _names_skill(value: object, skill: str, bundle: str | None) -> bool:
    """`value` is `<skill>` or `<plugin>:<skill>`; `bundle`, when known, is
    the only plugin that counts."""
    if not isinstance(value, str):
        return False
    plugin, _, name = value.lstrip("/").rpartition(":")
    return name == skill and (not plugin or bundle is None or plugin == bundle)


def _resolve(path: str, cwd: str) -> str:
    return os.path.realpath(os.path.join(cwd, os.path.expanduser(path)))


def _shell_read(command: str, cwd: str, target: str) -> tuple[bool | None, str]:
    """(whether `command` printed `target`, the directory it ended in). None
    when the command's text cannot say."""
    indirect = "SKILL" in command and any(mark in command for mark in _INDIRECT)
    lexer = shlex.shlex(command, posix=True, punctuation_chars="();<>|&\n")
    lexer.whitespace = " \t\r"
    lexer.whitespace_split = True
    try:
        tokens = list(lexer)
    except ValueError:
        return (None if "SKILL" in command else False), cwd
    words: list[str] = []
    redirected = False
    for token in [*tokens, "\n"]:
        if token and set(token) <= set("();|&\n"):
            if words[:1] == ["cd"] and len(words) == 2:
                cwd = _resolve(words[1], cwd)
            elif words and Path(words[0]).name in _READERS and any(
                    fnmatch.fnmatchcase(target, _resolve(arg, cwd)) for arg in words[1:]):
                return True, cwd
            words = []
        elif token and set(token) <= set("<>&"):
            redirected = ">" in token
        elif redirected:
            redirected = False  # a file the command writes, not one it reads
        else:
            words.append(token)
    return (None if indirect else False), cwd


def detect(messages: object, *, skill: str, skill_md: Path, workspace: Path,
           bundle: str | None = None, prompts: tuple = ()) -> dict:
    """One with arm's `skill_opened`. `messages` is each CLI call's decoded
    output (a `--verbose` message array), `skill_md` the SKILL.md the arm was
    given, `prompts` the prompt and follow-ups sent to it."""
    if any(isinstance(text, str) and text.lstrip().startswith("/")
           and _names_skill((text.split() or [""])[0], skill, bundle) for text in prompts):
        return unknown("prompt_invokes_skill")
    if not isinstance(messages, list) or not messages:
        return unknown("no_transcript")
    complete = all(isinstance(turn, list) for turn in messages)
    target = os.path.realpath(skill_md)
    cwd = os.path.realpath(workspace)
    unsure = False
    for name, args in _calls([turn for turn in messages if isinstance(turn, list)]):
        if name == "Skill" and _names_skill(args.get("skill"), skill, bundle):
            return {"opened": True, "how": "skill-tool", "reason": None}
        read = False
        if name == "Read" and isinstance(args.get("file_path"), str):
            read = _resolve(args["file_path"], os.path.realpath(workspace)) == target
        elif name == "Bash" and isinstance(args.get("command"), str):
            read, cwd = _shell_read(args["command"], cwd, target)
        if read:
            return {"opened": True, "how": "read", "reason": None}
        unsure = unsure or read is None
    if not complete:
        return unknown("no_transcript")
    if unsure:
        return unknown("unresolved_command")
    return {"opened": False, "how": None, "reason": None}


def count(trials: list) -> dict | None:
    """An arm's `{"opened", "judged", "trials"}` over its trial summaries, or
    None when none carries the field. `judged` counts the trials whose
    `opened` is true or false."""
    blocks = [t.get("skill_opened") for t in trials]
    if not any(isinstance(b, dict) for b in blocks):
        return None
    judged = [b["opened"] for b in blocks
              if isinstance(b, dict) and isinstance(b.get("opened"), bool)]
    return {"opened": sum(judged), "judged": len(judged), "trials": len(trials)}
