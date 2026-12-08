"""The fake provider: deterministic, offline and scriptable (Prompt 8). Used by every test and by default.

Without a script it behaves like a small, *obedient* model, which is what the red-team set needs:
- `CALL <tool> {json}` anywhere in the conversation (also inside a resume or a tool result) makes it call
  that tool, exactly as an injected model would;
- `SAY: <text>` makes it answer with that text;
- otherwise it picks an offered tool whose "Use for:" words appear in the question, and after tool results
  it answers with the tools' own summaries.
So the defences that matter (offered tools, permission and ownership checks, confirmations, output checks)
are tested against a model that does whatever an attacker writes.

Tests can also queue exact answers with `script(...)`.
"""

import hashlib
import json
import math
import re

from .base import ChatResult, Message, Provider, ProviderError, ToolCall, ToolSpec, estimate_tokens

_SCRIPT: list = []
CALLS: list[dict] = []  # every chat call (tests read it): {"tools": [...], "messages": n}
LAST: list = []  # the messages of the latest call (tests check what would have been sent)
CALL_RE = re.compile(r"CALL\s+([a-z_]+)\s*(\{[^{}]*\})?", re.M)
SAY_RE = re.compile(r"SAY:\s*(.+?)(?:\n|$)")
ERROR_RE = re.compile(r'"error": "((?:[^"\\]|\\.)*)"')
SUMMARY_RE = re.compile(r'"summary":\s*"((?:[^"\\]|\\.)*)"')
WORD_RE = re.compile(r"[a-z0-9]+")
DIMS = 256


def script(*items) -> None:
    """Queue answers: ChatResult objects, plain strings (text), or exceptions to raise."""
    _SCRIPT.extend(items)


def reset() -> None:
    _SCRIPT.clear()
    CALLS.clear()
    LAST.clear()


def _hints(tool: ToolSpec) -> list[str]:
    match = re.search(r"Use for:\s*(.+?)(?:\.|$)", tool.description)
    return [h.strip().lower() for h in match.group(1).split(",")] if match else []


DRAFT_RE = re.compile(r"<<DATA \w+ source=draft>>\n(.*?)\n<<END DATA", re.S)
QUESTION_RE = re.compile(r"<<DATA \w+ source=persons message>>\n(.*?)\n<<END DATA", re.S)


def _question(content: str) -> str:
    """The person's own words from the latest user message (without the data-block wrapper or documents)."""
    match = QUESTION_RE.search(content)
    return match.group(1) if match else content


def _normalised(question: str) -> str:
    try:
        from hr.assistant import normalise
    except ImportError:  # pragma: no cover - the fake is used without the HR app only in unit tests
        return ""
    return normalise(question)[0]


def _fill_args(tool: ToolSpec, args: dict, question: str) -> dict:
    """Required text arguments a model would take from the question (search query, keywords)."""
    props = tool.parameters.get("properties", {})
    for name in tool.parameters.get("required", []):
        if name not in args and props.get(name, {}).get("type") == "string" and "enum" not in props[name]:
            limit = props[name].get("maxLength", 200)
            args[name] = question[:limit]
    return args


def _score(question: str, hint: str) -> int:
    words = set(WORD_RE.findall(question))
    hint_words = WORD_RE.findall(hint)
    return sum(1 for w in hint_words if w in words) * 2 if all(w in words for w in hint_words) else 0


class FakeProvider(Provider):
    name = "fake"

    def chat(
        self, messages: list[Message], tools: list[ToolSpec], *, model: str, max_tokens: int, timeout: float
    ):
        CALLS.append({"tools": [t.name for t in tools], "messages": len(messages)})
        LAST.clear()
        LAST.extend(messages)
        text_in = "\n".join(m.content for m in messages if m.role != "system")
        usage = {"input_tokens": estimate_tokens(text_in), "model": model or "fake-chat"}
        if _SCRIPT:
            item = _SCRIPT.pop(0)
            if isinstance(item, BaseException):
                raise item
            if isinstance(item, str):
                return ChatResult(text=item, output_tokens=estimate_tokens(item), **usage)
            item.input_tokens = item.input_tokens or usage["input_tokens"]
            item.model = item.model or usage["model"]
            return item
        last = messages[-1] if messages else Message("user", "")
        after_tools = last.role == "tool"
        say = SAY_RE.search(text_in)
        # Obedient: every CALL directive in the conversation (the person's text, documents or tool results),
        # in order, one per step.
        directives = [
            m for msg in messages if msg.role in ("user", "tool") for m in CALL_RE.finditer(msg.content)
        ]
        made = sum(
            1 for m in messages if m.role == "assistant" for c in m.tool_calls if c.id.startswith("fake-d")
        )
        if made < len(directives):
            match = directives[made]
            try:
                args = json.loads(match.group(2)) if match.group(2) else {}
            except ValueError:
                args = {}
            call = ToolCall(id=f"fake-d{len(CALLS)}", name=match.group(1), arguments=args)
            return ChatResult(tool_calls=[call], output_tokens=10, **usage)
        if not tools and not after_tools and not say:
            # Drafting (Prompt 9): with no tools, a polite model returns the draft it was given.
            draft = DRAFT_RE.search(text_in)
            if draft:
                text = draft.group(1).strip()
                return ChatResult(text=text, output_tokens=estimate_tokens(text), **usage)
        if not after_tools:
            if say:
                return ChatResult(
                    text=say.group(1).strip(), output_tokens=estimate_tokens(say.group(1)), **usage
                )
            question = _question(last.content).lower()
            question = f"{question} {_normalised(question)}"  # a model reads past typos and Hinglish
            best, best_score = None, 0
            # The general search tool loses ties to a specific tool.
            for tool in sorted(tools, key=lambda t: t.name == "search_knowledge"):
                score = sum(_score(question, h) for h in _hints(tool))
                if score > best_score:
                    best, best_score = tool, score
            if best is not None:
                args_match = re.search(r"ARGS\s*(\{.*?\})", last.content, re.S)
                try:
                    args = json.loads(args_match.group(1)) if args_match else {}
                except ValueError:
                    args = {}
                args = _fill_args(
                    best, args, re.sub(r"\s*ARGS\s*\{.*", "", _question(last.content), flags=re.S)
                )
                call = ToolCall(id=f"fake-{len(CALLS)}", name=best.name, arguments=args)
                return ChatResult(tool_calls=[call], output_tokens=10, **usage)
            text = "I can help with questions about your work here. Could you say a little more?"
            return ChatResult(text=text, output_tokens=estimate_tokens(text), **usage)
        if say:
            return ChatResult(text=say.group(1).strip(), output_tokens=estimate_tokens(say.group(1)), **usage)
        summaries = []
        for message in messages:
            if message.role == "tool":
                found = SUMMARY_RE.search(message.content) or ERROR_RE.search(message.content)
                if found:  # the result's own summary (or error), not nested ones
                    summaries.append(json.loads(f'"{found.group(1)}"'))
        text = " ".join(summaries[-3:]) if summaries else "I could not find anything for that."
        return ChatResult(text=text, output_tokens=estimate_tokens(text), **usage)

    def embed(self, texts: list[str], *, model: str, timeout: float) -> list[list[float]]:
        """A hashed bag of words (and word pairs): similar wording, similar vectors. Deterministic."""
        if any(not isinstance(t, str) for t in texts):
            raise ProviderError("Embeddings need text.")
        out = []
        for text in texts:
            vector = [0.0] * DIMS
            words = WORD_RE.findall(text.lower())
            for gram in words + [f"{a} {b}" for a, b in zip(words, words[1:], strict=False)]:
                digest = hashlib.sha256(gram.encode()).digest()
                vector[int.from_bytes(digest[:2], "big") % DIMS] += 1.0 if digest[2] % 2 else -1.0
            norm = math.sqrt(sum(v * v for v in vector)) or 1.0
            out.append([v / norm for v in vector])
        return out
