"""Small, dependency-free helpers for extracting useful Claude Code transcript data."""

import json
import re
from collections import OrderedDict
from datetime import datetime


# These are inserted by the Claude Code harness, rather than written by the
# person using it.  Keep this deliberately narrow: ordinary XML in a prompt is
# still a real prompt.
_HARNESS_TAG = re.compile(
    r"<(?:system-reminder|command-name|command-message|"
    r"local-command-[a-z0-9_-]+|task-notification|internal-[a-z0-9_-]+)"
    r"(?:\s[^>]*)?>.*?</(?:system-reminder|command-name|command-message|"
    r"local-command-[a-z0-9_-]+|task-notification|internal-[a-z0-9_-]+)\s*>",
    re.IGNORECASE | re.DOTALL,
)
_HARNESS_SELF_CLOSING = re.compile(
    r"<(?:system-reminder|command-name|command-message|"
    r"local-command-[a-z0-9_-]+|task-notification|internal-[a-z0-9_-]+)"
    r"(?:\s[^>]*)?\s*/>",
    re.IGNORECASE,
)


def _entries(path):
    """Yield valid JSON objects from a JSONL file, without raising for input."""
    try:
        with open(path, "r", encoding="utf-8") as handle:
            for line in handle:
                try:
                    entry = json.loads(line)
                except (TypeError, ValueError):
                    continue
                if isinstance(entry, dict):
                    yield entry
    except (OSError, UnicodeError):
        return


def _content(entry):
    message = entry.get("message")
    if isinstance(message, dict):
        return message.get("content")
    return entry.get("content")


def _text_parts(content):
    if isinstance(content, str):
        return [content]
    if isinstance(content, dict):
        return [content["text"]] if isinstance(content.get("text"), str) else []
    if not isinstance(content, list):
        return []
    return [
        block["text"]
        for block in content
        if isinstance(block, dict)
        and block.get("type") == "text"
        and isinstance(block.get("text"), str)
    ]


def _clean_harness_text(text):
    text = _HARNESS_TAG.sub("", text)
    text = _HARNESS_SELF_CLOSING.sub("", text)
    return text.strip()


def _is_real_user(entry):
    return (
        entry.get("type") == "user"
        and not entry.get("isMeta", False)
        and not entry.get("isSidechain", False)
    )


def _tool_uses(entry):
    content = _content(entry)
    if not isinstance(content, list):
        return []
    return [
        block
        for block in content
        if isinstance(block, dict) and block.get("type") == "tool_use"
    ]


def _timestamp(value):
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return float(value)
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).timestamp()
    except ValueError:
        try:
            return float(value)
        except ValueError:
            return None


def _task_text(item):
    if not isinstance(item, dict):
        return ""
    for key in ("content", "subject", "description", "title", "prompt"):
        value = item.get(key)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return ""


def _add_unique(values, value):
    if value and value not in values:
        values.append(value)


def parse(path: str, n_prompts: int = 5) -> dict:
    """Extract concise handoff information from a Claude Code JSONL transcript."""
    prompts = []
    files = []
    latest_todos = None
    task_state = OrderedDict()
    last_assistant = ""
    last_timestamp = None

    for entry in _entries(path):
        if "timestamp" in entry:
            parsed_timestamp = _timestamp(entry.get("timestamp"))
            if parsed_timestamp is not None:
                last_timestamp = parsed_timestamp

        if _is_real_user(entry):
            prompt = _clean_harness_text("\n".join(_text_parts(_content(entry))))
            if prompt:
                prompts.append(prompt[:500])

        if (
            entry.get("type") == "assistant"
            and not entry.get("isMeta", False)
            and not entry.get("isSidechain", False)
        ):
            assistant_text = "\n".join(_text_parts(_content(entry))).strip()
            if assistant_text:
                last_assistant = assistant_text[:1500]

        for tool in _tool_uses(entry):
            name = tool.get("name")
            tool_input = tool.get("input")
            if not isinstance(tool_input, dict):
                tool_input = {}

            if name in ("Edit", "Write", "NotebookEdit"):
                for key in ("file_path", "notebook_path", "path"):
                    value = tool_input.get(key)
                    if isinstance(value, str) and value:
                        _add_unique(files, value)
                        break

            if name == "TodoWrite" and isinstance(tool_input.get("todos"), list):
                latest_todos = [
                    _task_text(todo)
                    for todo in tool_input["todos"]
                    if isinstance(todo, dict) and todo.get("status") != "completed"
                ]
                latest_todos = [todo for todo in latest_todos if todo]

            elif name == "TaskCreate":
                task_id = tool_input.get("taskId", tool_input.get("task_id"))
                text = _task_text(tool_input)
                key = str(task_id) if task_id is not None else text
                if key:
                    task_state[key] = {
                        "text": text or task_state.get(key, {}).get("text", ""),
                        "status": tool_input.get("status", "pending"),
                    }

            elif name == "TaskUpdate":
                task_id = tool_input.get("taskId", tool_input.get("task_id"))
                text = _task_text(tool_input)
                key = str(task_id) if task_id is not None else text
                if key:
                    old = task_state.get(key, {})
                    task_state[key] = {
                        "text": text or old.get("text", ""),
                        "status": tool_input.get("status", old.get("status", "pending")),
                    }

    try:
        prompt_limit = max(0, int(n_prompts))
    except (TypeError, ValueError):
        prompt_limit = 5
    selected_prompts = prompts[-prompt_limit:] if prompt_limit else []

    open_tasks = []
    if latest_todos is not None:
        for todo in latest_todos:
            _add_unique(open_tasks, todo)
    for task in task_state.values():
        if task.get("status") != "completed":
            _add_unique(open_tasks, task.get("text", ""))

    return {
        "user_prompts": selected_prompts,
        "files_touched": files,
        "open_tasks": open_tasks,
        "last_assistant": last_assistant,
        "last_timestamp": last_timestamp,
    }


def _short_tool_arg(tool_input):
    if not isinstance(tool_input, dict):
        return ""
    for key in ("file_path", "notebook_path", "path", "command", "description", "prompt"):
        value = tool_input.get(key)
        if isinstance(value, str) and value.strip():
            return " ".join(value.split())[:300]
    try:
        return json.dumps(tool_input, ensure_ascii=False, separators=(",", ":"))[:300]
    except (TypeError, ValueError):
        return ""


def _fit_line(line, limit):
    if len(line) <= limit:
        return line
    label, separator, body = line.partition(": ")
    if not separator or len(label) + len(separator) >= limit:
        return line[-limit:]
    return label + separator + body[-(limit - len(label) - len(separator)):]


def excerpt(path: str, max_chars: int = 20000) -> str:
    """Return a bounded, chronological plain-text tail of the conversation."""
    try:
        limit = max(0, int(max_chars))
    except (TypeError, ValueError):
        limit = 20000
    if not limit:
        return ""

    lines = []
    for entry in _entries(path):
        if entry.get("isMeta", False) or entry.get("isSidechain", False):
            continue
        if _is_real_user(entry):
            text = _clean_harness_text("\n".join(_text_parts(_content(entry))))
            if text:
                lines.append("USER: " + " ".join(text.split()))
        elif entry.get("type") == "assistant":
            text = "\n".join(_text_parts(_content(entry))).strip()
            if text:
                lines.append("ASSISTANT: " + " ".join(text.split()))

        for tool in _tool_uses(entry):
            name = tool.get("name")
            if isinstance(name, str) and name:
                argument = _short_tool_arg(tool.get("input"))
                lines.append("TOOL: " + name + (" " + argument if argument else ""))

    kept = []
    used = 0
    for line in reversed(lines):
        separator = 1 if kept else 0
        if used + len(line) + separator <= limit:
            kept.append(line)
            used += len(line) + separator
        elif not kept:
            kept.append(_fit_line(line, limit))
            used = len(kept[0])
        else:
            break
    return "\n".join(reversed(kept))


_CODEX_RUN = re.compile(r"(?:^|[;&|(]\s*)codex\s+exec\b", re.MULTILINE)


def last_turn(path):
    """Shape of the turn since the last typed prompt: output tokens, tool calls, delegations
    (Agent calls and `codex exec` runs). Usage repeats per content block, so dedupe by message id."""
    out, tools, delegated, seen = 0, 0, 0, set()
    for entry in _entries(path):
        if entry.get("isSidechain", False):
            continue
        if _is_real_user(entry) and _clean_harness_text("\n".join(_text_parts(_content(entry)))):
            out, tools, delegated, seen = 0, 0, 0, set()
            continue
        if entry.get("type") != "assistant":
            continue
        message = entry.get("message") if isinstance(entry.get("message"), dict) else {}
        usage = message.get("usage") if isinstance(message.get("usage"), dict) else {}
        mid = message.get("id")
        if mid not in seen and isinstance(usage.get("output_tokens"), int):
            out += usage["output_tokens"]
            if mid:
                seen.add(mid)
        for tool in _tool_uses(entry):
            tools += 1
            command = (tool.get("input") or {}).get("command") if isinstance(tool.get("input"), dict) else None
            if tool.get("name") in ("Agent", "Task") or (isinstance(command, str) and _CODEX_RUN.search(command)):
                delegated += 1
    return {"out_tok": out, "tools": tools, "delegated": delegated}
