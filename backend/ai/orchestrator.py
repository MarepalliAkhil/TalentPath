"""HIRA's orchestrator (Prompt 8): one turn of the AI assistant, with every guard in order.

    session user -> agent (role + lifecycle) -> gate (switches, consent, caps, budget, breaker)
      -> refusal precheck -> model with ONLY the agent's permitted tools -> tool calls checked on the
      server (writes become proposal cards) -> output checks (secrets, instructions, numbers) -> answer
      -> encrypted memory, call log (hashes and counts only)

Any "no" from the gate, and any provider failure, answers with HIRA's rule-based engine instead, silently:
the person just gets the basic answer.
"""

import hashlib
import json
import time
from collections.abc import Iterator

from . import agents, control, safety, tools
from .models import AICall, AIMemory, AIToolCall, Outcome
from .providers import Message, NotConfigured, ProviderError, chat_model, chat_provider
from .providers.base import split_for_stream

MAX_MESSAGE = 1000


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def load_memory(user, turns: int) -> list[dict]:
    if turns <= 0:
        return []
    row = AIMemory.objects.filter(user=user).first()
    if row is None:
        return []
    try:
        items = json.loads(row.messages or "[]")
    except ValueError:
        return []
    return items[-turns * 2 :]


def save_memory(user, items: list[dict], turns: int) -> None:
    if turns <= 0:
        return
    AIMemory.objects.update_or_create(user=user, defaults={"messages": json.dumps(items[-turns * 2 :])})


def clear_memory(user) -> int:
    return AIMemory.objects.filter(user=user).delete()[0]


def basic_reply(message: str, user) -> dict:
    from hira.services import answer

    return answer(message, user)


def _log(user, agent, outcome, started, *, tools_used=(), tool_rows=(), tokens=(0, 0), model="", text=""):
    call = AICall.objects.create(
        user=user,
        role=getattr(user, "role", "anonymous"),
        lifecycle_status=getattr(user, "lifecycle_status", ""),
        agent=agent or "",
        provider=chat_provider().name if outcome not in (Outcome.OFF,) else "",
        model=model,
        tools=list(tools_used),
        outcome=outcome,
        latency_ms=int((time.monotonic() - started) * 1000),
        input_tokens=tokens[0],
        output_tokens=tokens[1],
        cost_inr=control.estimate_cost(*tokens),
        input_hash=_hash(text),
    )
    for name, out, latency in tool_rows:
        AIToolCall.objects.create(call=call, tool=name, outcome=out, latency_ms=latency)
    return call


def turn(user, message: str, request=None, documents=()) -> Iterator[dict]:
    """Events: meta, text (pieces), proposal, done; or basic (the rule-based reply) when the model is
    not used.

    `documents` are (source, text) pairs (a resume, an uploaded file, a job description). They are cleaned
    and wrapped as data, never as instructions, next to the person's message."""
    started = time.monotonic()
    message = safety.clean(message, limit=MAX_MESSAGE).strip()
    s = control.get_settings()
    agent = agents.route(user, message)
    reason = control.gate(user, agent, s)
    if reason is not None:
        if s.enabled and reason not in (Outcome.OFF,):
            _log(user, agent, reason, started, text=message)
        yield {"type": "basic", "reason": reason, "reply": basic_reply(message, user)}
        return

    refusal = safety.precheck(message)
    if refusal:
        _log(user, agent, Outcome.REFUSED, started, text=message)
        yield {"type": "meta", "agent": agent, "ai": True}
        yield from _emit(refusal)
        yield {
            "type": "done",
            "answer": refusal,
            "agent": agent,
            "outcome": Outcome.REFUSED,
            "ai_generated": False,
        }
        return

    ctx = tools.Ctx(user=user, request=request, message=message)
    offered = tools.tools_for(user, agent)
    offered_names = [t.name for t in offered]
    memory = load_memory(user, s.memory_turns)
    messages = [Message("system", agents.system_prompt(agent, user))]
    for item in memory:
        messages.append(Message(item["role"], item["content"]))
    parts = [safety.data_block("person's message", message)]
    parts += [safety.data_block(source, text) for source, text in documents]
    messages.append(Message("user", "\n\n".join(parts)))

    provider, model = chat_provider(), chat_model()
    tokens = [0, 0]
    tool_rows, tools_used, results, proposals = [], [], [], []
    answer, outcome = "", Outcome.OK
    yield {"type": "meta", "agent": agent, "ai": True}
    try:
        for _ in range(s.max_tool_calls + 1):
            result = _chat(provider, messages, offered, model, s)
            tokens[0] += result.input_tokens
            tokens[1] += result.output_tokens
            if not result.tool_calls:
                answer = result.text.strip()
                break
            if len(tools_used) >= s.max_tool_calls:
                answer = ""
                break
            messages.append(Message("assistant", result.text, tool_calls=result.tool_calls))
            for call in result.tool_calls[: max(0, s.max_tool_calls - len(tools_used))]:
                tools_used.append(call.name)
                out, payload = tools.run(ctx, call.name, call.arguments, offered_names)
                tool_rows.append((call.name, out, getattr(ctx, "last_latency", 0)))
                if "proposal" in payload:
                    proposals.append(payload["proposal"])
                    yield {"type": "proposal", "proposal": payload["proposal"]}
                pay = tools.TOOLS[call.name].pay if call.name in tools.TOOLS else False
                text = json.dumps(payload, default=str)
                results.append(text)
                messages.append(
                    Message(
                        "tool",
                        safety.data_block(f"tool {call.name}", text, redact_ids=not pay),
                        tool_call_id=call.id,
                        name=call.name,
                    )
                )
    except (ProviderError, NotConfigured):
        control.record_failure(s)
        _log(
            user,
            agent,
            Outcome.ERROR,
            started,
            tools_used=tools_used,
            tool_rows=tool_rows,
            tokens=tuple(tokens),
            model=model,
            text=message,
        )
        yield {"type": "basic", "reason": Outcome.ERROR, "reply": basic_reply(message, user)}
        return
    control.record_success()

    summaries = [json.loads(r).get("summary") or json.loads(r).get("error") or "" for r in results]
    problem = safety.output_problem(answer, control.configured_secrets())
    if not problem and any(tools.TOOLS[t].protected for t in tools_used if t in tools.TOOLS):
        from .copilot import protected_hits

        if protected_hits(answer, getattr(ctx, "protected_known", ())):
            answer = ""  # a summary may never mention or guess protected information: use the template
    if problem:
        answer, outcome = safety.REFUSAL_TEXT, Outcome.REFUSED
    elif not answer or not safety.numbers_ok(
        answer, [*results, *[m["content"] for m in memory if m["role"] == "assistant"]], [message]
    ):
        if answer or summaries:
            outcome = Outcome.TEMPLATE
        answer = (
            " ".join(s for s in summaries if s)
            or "I could not find that in your records. Try the menu, or ask me another way."
        )
    answer = _with_citation(answer, results, outcome)[:2000]

    save_memory(
        user,
        [
            *memory,
            {"role": "user", "content": safety.redact(message)},
            {"role": "assistant", "content": safety.redact(answer)},
        ],
        s.memory_turns,
    )
    _log(
        user,
        agent,
        outcome,
        started,
        tools_used=tools_used,
        tool_rows=tool_rows,
        tokens=tuple(tokens),
        model=model,
        text=message,
    )
    yield from _emit(answer)
    yield {
        "type": "done",
        "answer": answer,
        "agent": agent,
        "outcome": outcome,
        "ai_generated": outcome == Outcome.OK,
        "proposals": proposals,
    }


def _with_citation(answer: str, results: list[str], outcome) -> str:
    """Prompt 10: a handbook answer always names the exact section with its link. If the model's answer
    does not, the first cited section is added."""
    if outcome == Outcome.REFUSED:
        return answer
    cites = []
    for raw in results:
        try:
            cites += json.loads(raw).get("cite") or []
        except (ValueError, AttributeError):
            continue
    if not cites:
        return answer
    links = [c[c.rfind("(") + 1 : -1] for c in cites]
    if any(link and link in answer for link in links):
        return answer
    return f"{answer} Source: {cites[0]}."


def _chat(provider, messages, offered, model, s):
    last = None
    for _attempt in range(s.retries + 1):
        try:
            return provider.chat(
                messages,
                [t.spec() for t in offered],
                model=model,
                max_tokens=s.max_output_tokens,
                timeout=s.timeout_seconds,
            )
        except NotConfigured:
            raise
        except ProviderError as exc:
            last = exc
    raise last or ProviderError("No answer.")


def _emit(text: str) -> Iterator[dict]:
    for piece in split_for_stream(text):
        yield {"type": "text", "delta": piece}


def run(user, message: str, request=None, documents=()) -> dict:
    """The whole turn as one JSON answer (used without streaming)."""
    out = {"mode": "ai", "answer": "", "proposals": []}
    for event in turn(user, message, request, documents):
        if event["type"] == "basic":
            return {"mode": "basic", "reason": event["reason"], "reply": event["reply"]}
        if event["type"] == "done":
            out.update({k: v for k, v in event.items() if k != "type"})
    return out
