"""LangGraph agent per §7.1-§7.4.

Nodes: load_context, route, agent, tools, finalize
Conditional edges: after_route, after_agent, after_tools
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import TYPE_CHECKING, Any

from langchain_core.runnables import RunnableConfig

from app.agent.llm_round import llm_round
from app.agent.prompts import build_language_directive, build_system_prompt
from app.agent.router import RoutingContext
from app.agent.state import GraphState, Terminal
from app.memory.privacy import filter as filter_for_memory, redact_pii
from app.observability.trace import Span
from app.protocol.errors import DomainError
from app.providers.base import Message, ToolCall, ToolSpec
from app.voice.language import detect_lang, is_short

if TYPE_CHECKING:
    from app.agent.router import Router
    from app.agent.skills import SkillRegistry
    from app.domain.actions import ActionService
    from app.memory.profile_store import ProfileStore
    from app.memory.soft import SoftMemory
    from app.providers.base import LLMProvider
    from app.rag.index import KnowledgeIndex

logger = logging.getLogger(__name__)

# Config keys
MEM_MIN_SCORE = 0.3
MEMORY_SEARCH_TIMEOUT_S = 3.0


# ====================
# Node: load_context
# ====================


async def load_context(state: GraphState, config: RunnableConfig) -> dict:
    """Load patient context, memories, and pending action.

    Returns updates: {patient, memories, pending}
    """
    turn = config["configurable"]["turn"]
    deps = config["configurable"]["deps"]

    patient_id = turn.session.patient_id
    if not patient_id:
        return {"patient": None, "memories": [], "pending": None}

    start_ms = int(time.time() * 1000)

    # Load profile and search memories concurrently
    profile_store: ProfileStore = deps.profile_store
    soft_memory: SoftMemory = deps.soft_memory

    async def load_profile():
        return await profile_store.get_context(patient_id)

    async def search_mem():
        try:
            return await asyncio.wait_for(
                soft_memory.search(patient_id, state["user_text"], limit=5),
                timeout=MEMORY_SEARCH_TIMEOUT_S,
            )
        except asyncio.TimeoutError:
            turn.trace.flags.append("memory_timeout")
            return []

    patient, memories_raw = await asyncio.gather(load_profile(), search_mem())

    # Filter memories by score
    memories = [m for m in memories_raw if m.score >= MEM_MIN_SCORE]

    # Label profile facts P1, P2, ... and memories M1, M2, ...
    if patient:
        facts = patient.facts()
        for i, (item_id, text) in enumerate(facts, 1):
            label = f"P{i}"
            turn.issued_labels[label] = ("profile", item_id)

    for i, mem in enumerate(memories, 1):
        label = f"M{i}"
        mem.label = label
        turn.issued_labels[label] = ("memory", mem.id)

    # Register labels with the citation gate so [P#]/[M#] replies are allowed
    if turn.speech:
        for label in turn.issued_labels:
            turn.speech.add_citation(label)

    # Update pronunciation lexicon
    if patient and turn.speech:
        from app.voice.lexicon import Lexicon
        from app.agent.tools import _get_clinic

        turn.speech.set_lexicon(Lexicon.build(_get_clinic(), patient))

    # Load pending action
    pending = None
    if turn.session.pending:
        pending = turn.session.pending

    end_ms = int(time.time() * 1000)
    turn.trace.spans.append(Span(name="load_context", start_ms=start_ms, dur_ms=end_ms - start_ms, ok=True))

    turn.trace.memory["hits"] = [m.label for m in memories]

    return {"patient": patient, "memories": memories, "pending": pending}


# ====================
# Node: route
# ====================


async def route(state: GraphState, config: RunnableConfig) -> dict:
    """Route to skill or terminal template.

    Returns updates: {skill, route_method, route_score, possibly terminal}
    """
    turn = config["configurable"]["turn"]
    deps = config["configurable"]["deps"]

    router: Router = deps.router

    start_ms = int(time.time() * 1000)

    result = router.route(RoutingContext(
        text=state["user_text"],
        pending_action=state.get("pending"),
        last_skill=turn.session.last_skill,
        is_short=is_short(state["user_text"]),
        offered_slots=bool(getattr(turn.session, "offered_slots", None)),
    ))

    end_ms = int(time.time() * 1000)
    turn.trace.metrics["route_ms"] = end_ms - start_ms

    # Emit route_selected event
    await turn.emit("route_selected", {
        "skill": result.skill,
        "method": result.method,
        "score": result.score,
    })

    turn.trace.route = {
        "skill": result.skill,
        "method": result.method,
        "score": result.score,
    }

    # Terminal routes
    from app.agent.router import TERMINAL_ROUTES
    if result.skill in TERMINAL_ROUTES:
        template_key = TERMINAL_ROUTES[result.skill]
        return {
            "skill": result.skill,
            "route_method": result.method,
            "route_score": result.score,
            "terminal": Terminal(template=template_key),
        }

    return {
        "skill": result.skill,
        "route_method": result.method,
        "route_score": result.score,
    }


# ====================
# Node: agent
# ====================


async def agent(state: GraphState, config: RunnableConfig) -> dict:
    """Execute LLM round with skill SOP and tools.

    Returns updates: {messages, round_no, last_calls}
    """
    turn = config["configurable"]["turn"]
    deps = config["configurable"]["deps"]

    skill_registry: SkillRegistry = deps.skill_registry
    llm: LLMProvider = deps.llm

    skill_name = state["skill"]
    skill_spec = skill_registry.get(skill_name)

    round_no = state.get("round_no", 0) + 1

    # Build messages on first round
    if round_no == 1:
        messages = build_messages(
            state=state,
            turn=turn,
            deps=deps,
            skill_spec=skill_spec,
            history=config["configurable"].get("history"),
        )
    else:
        messages = state["messages"]

    # Build tool specs
    tool_specs = [deps.tool_registry.get_spec(name) for name in skill_spec.tools]

    # Stream LLM
    span_start = int(time.time() * 1000)

    logger.info("graph.agent: skill=%s round=%s messages=%d tools=%d", skill_name, round_no, len(messages), len(tool_specs))
    try:
        assistant_text, tool_calls_raw, usage = await llm_round(
            llm=llm,
            messages=messages,
            tools=tool_specs,
            speech_feed=turn.speech.feed,
            trace=turn.trace,
        )
        logger.info("graph.agent done: round=%s text_len=%d tool_calls=%d text=%r", round_no, len(assistant_text or ''), len(tool_calls_raw or []), (assistant_text or '')[:200])
    except Exception as e:
        logger.exception("LLM round failed")
        # Record error and return terminal
        turn.trace.error_code = "LLM_ERROR"
        turn.trace.flags.append("llm_error")
        return {
            "messages": messages,
            "round_no": round_no,
            "last_calls": [],
            "terminal": Terminal(template="error_generic"),
        }

    span_end = int(time.time() * 1000)
    turn.trace.spans.append(Span(
        name=f"llm_round_{round_no}",
        start_ms=span_start,
        dur_ms=span_end - span_start,
        ok=True,
    ))

    # Convert tool calls
    last_calls = [ToolCall(**tc.model_dump()) if hasattr(tc, 'model_dump') else tc for tc in tool_calls_raw]

    # Append assistant message
    assistant_msg = Message(
        role="assistant",
        content=assistant_text,
        tool_calls=last_calls,
    )
    messages.append(assistant_msg)

    # Visible text is recorded by SpeechOutput as each sentence is emitted,
    # so blocked and never-played sentences stay out of history.
    if assistant_text.strip():
        # Record when the model wrote a different language than it was told to.
        # Without this the wrong language ships silently: the stored message
        # still carries reply_lang as its label.
        written = detect_lang(assistant_text)
        if written is not None and written != state["reply_lang"]:
            turn.trace.lang["written"] = written
            turn.trace.flags.append("reply_lang_mismatch")

    return {
        "messages": messages,
        "round_no": round_no,
        "last_calls": last_calls,
    }


# ====================
# Node: tools
# ====================


async def tools(state: GraphState, config: RunnableConfig) -> dict:
    """Dispatch tool calls and decide terminal.

    Returns updates: {messages, possibly terminal, possibly patient/memories}
    """
    turn = config["configurable"]["turn"]
    deps = config["configurable"]["deps"]

    skill_registry: SkillRegistry = deps.skill_registry
    skill_name = state["skill"]
    skill_spec = skill_registry.get(skill_name)

    last_calls = state["last_calls"]
    messages = state["messages"]

    # Dispatch tools
    tool_results = await dispatch_tools(
        calls=last_calls,
        allowed_tools=skill_spec.tools,
        turn=turn,
        deps=deps,
    )

    # Append tool messages
    for call, result in zip(last_calls, tool_results):
        tool_msg = Message(
            role="tool",
            content=result.content,
            tool_call_id=call.id,
            name=call.name,
        )
        messages.append(tool_msg)

    # Check if identify_patient succeeded and reload context
    reload_context = False
    for call, result in zip(last_calls, tool_results):
        if call.name == "identify_patient" and result.ok:
            reload_context = True
            break

    updates = {"messages": messages}

    if reload_context:
        # Reload patient and memories
        patient_id = turn.session.patient_id
        if patient_id:
            patient = await deps.profile_store.get_context(patient_id)
            memories_raw = await deps.soft_memory.search(patient_id, state["user_text"], limit=5)
            memories = [m for m in memories_raw if m.score >= MEM_MIN_SCORE]

            # Re-label
            if patient:
                facts = patient.facts()
                for i, (item_id, text) in enumerate(facts, 1):
                    label = f"P{i}"
                    turn.issued_labels[label] = ("profile", item_id)

            for i, mem in enumerate(memories, 1):
                label = f"M{i}"
                mem.label = label
                turn.issued_labels[label] = ("memory", mem.id)

            # Register re-issued labels with the citation gate
            if turn.speech:
                for label in turn.issued_labels:
                    turn.speech.add_citation(label)

            updates["patient"] = patient
            updates["memories"] = memories

            # Rebuild system message
            new_system = build_system_prompt(
                clinic=deps.clinic_data,
                reply_lang=state["reply_lang"],
                skill_name=skill_name,
                skill_sop=skill_spec.sop,
                patient=patient.model_dump() if patient else None,
                memories=[m.model_dump() for m in memories],
                pending_action=state.get("pending"),
                asr_low_confidence=state.get("asr_low_confidence", False),
                now=turn.now,
            )
            messages[0] = Message(role="system", content=new_system)

    # Decide terminal
    terminal = decide_terminal(tool_results, turn, deps)
    if terminal:
        updates["terminal"] = terminal

    # Check max rounds
    round_no = state.get("round_no", 0)
    if not terminal and round_no >= skill_spec.max_rounds:
        turn.trace.flags.append("max_rounds")
        updates["terminal"] = Terminal(template="error_generic")

    return updates


# ====================
# Node: finalize
# ====================


async def finalize(state: GraphState, config: RunnableConfig) -> dict:
    """Finalize turn: play terminal template, mark memory write eligibility.

    Returns empty dict (no state changes).
    """
    turn = config["configurable"]["turn"]
    deps = config["configurable"]["deps"]

    terminal = state.get("terminal")
    if terminal:
        # Handle handoff terminal: create handoff record
        if terminal.template == "handoff_requested":
            await create_handoff(turn, deps, reason="user_request")

        # Play template
        await turn.speech.say_template(terminal.template, terminal.vars, terminal.vars)

        # Clear last_skill if this was a terminal route
        from app.agent.router import TERMINAL_ROUTES
        if state.get("skill") in TERMINAL_ROUTES or state.get("skill") == "handoff":
            turn.session.last_skill = None
        else:
            turn.session.last_skill = state.get("skill")
    else:
        # Update last_skill
        turn.session.last_skill = state.get("skill")

    # Mark memory write eligibility
    turn.memory_write_eligible = memory_write_allowed(state, turn)

    return {}


# ====================
# Conditional edges
# ====================


def after_route(state: GraphState) -> str:
    """After route: go to finalize if terminal, else agent."""
    return "finalize" if state.get("terminal") else "agent"


def after_agent(state: GraphState) -> str:
    """After agent: go to tools if calls, else finalize."""
    return "tools" if state.get("last_calls") else "finalize"


def after_tools(state: GraphState) -> str:
    """After tools: go to finalize if terminal, else agent."""
    return "finalize" if state.get("terminal") else "agent"


# ====================
# Build graph
# ====================


def build_graph():
    """Build LangGraph per §7.4."""
    try:
        from langgraph.graph import StateGraph, END, START

        g = StateGraph(GraphState)
        g.add_node("load_context", load_context)
        g.add_node("route", route)
        g.add_node("agent", agent)
        g.add_node("tools", tools)
        g.add_node("finalize", finalize)

        g.add_edge(START, "load_context")
        g.add_edge("load_context", "route")
        g.add_conditional_edges("route", after_route, {"agent": "agent", "finalize": "finalize"})
        g.add_conditional_edges("agent", after_agent, {"tools": "tools", "finalize": "finalize"})
        g.add_conditional_edges("tools", after_tools, {"agent": "agent", "finalize": "finalize"})
        g.add_edge("finalize", END)

        return g.compile()
    except ImportError:
        logger.warning("LangGraph not installed, graph unavailable")
        return None


# ====================
# Helpers
# ====================


def build_messages(state: GraphState, turn, deps, skill_spec, history=None) -> list[Message]:
    """Build message list: system + history + user."""
    # System prompt
    system_text = build_system_prompt(
        clinic=deps.clinic_data,
        reply_lang=state["reply_lang"],
        skill_name=skill_spec.name,
        skill_sop=skill_spec.sop,
        patient=state.get("patient").model_dump() if state.get("patient") else None,
        memories=[m.model_dump() for m in state.get("memories", [])],
        pending_action=state.get("pending"),
        asr_low_confidence=state.get("asr_low_confidence", False),
        now=turn.now,
    )

    messages = [Message(role="system", content=system_text)]

    # History
    if history is not None:
        history_msgs = history.build_messages()
        for role, content, lang in history_msgs:
            messages.append(Message(role=role, content=content))

    # Current user message
    messages.append(Message(role="user", content=state["user_text"]))

    # Restate the language rule after the history window. The history keeps up
    # to 8 turns of the previous language, which otherwise outweighs the rule
    # stated in the system prompt when the caller switches language.
    messages.append(
        Message(role="system", content=build_language_directive(state["reply_lang"]))
    )

    return messages


async def dispatch_tools(calls: list[ToolCall], allowed_tools: list[str], turn, deps) -> list[Any]:
    """Dispatch tool calls per §7.7 rules 1-9.

    Returns list of ToolResult objects.
    """
    from dataclasses import dataclass

    @dataclass
    class ToolResult:
        ok: bool
        content: str
        data: dict | None = None

    results = []
    action_proposed = False
    filler_played = False

    for call in calls:
        span_start = int(time.time() * 1000)

        # Emit tool_started
        await turn.emit("tool_started", {"name": call.name, "call_id": call.id})

        # Filler: play once per turn on first tool call
        if deps.settings.enable_filler and not filler_played and not call.name.startswith("propose_"):
            filler_played = True
            await turn.speech.say_template("filler_checking", {}, {})

        # Check if tool allowed
        if call.name not in allowed_tools:
            result = ToolResult(ok=False, content=json_error("UNKNOWN_TOOL", "Tool not available in this skill"))
            results.append(result)
            await turn.emit("tool_finished", {"name": call.name, "call_id": call.id, "ok": False})
            continue

        # Get tool implementation
        tool_impl = deps.tool_registry.get_impl(call.name)
        if not tool_impl:
            result = ToolResult(ok=False, content=json_error("UNKNOWN_TOOL", "Tool not found"))
            results.append(result)
            await turn.emit("tool_finished", {"name": call.name, "call_id": call.id, "ok": False})
            continue

        # Dispatch
        try:
            # Check action limit: max 1 propose per turn
            if call.name.startswith("propose_"):
                if action_proposed:
                    result = ToolResult(ok=False, content=json_error("ONE_ACTION_PER_TURN", "Only one action per turn"))
                    results.append(result)
                    await turn.emit("tool_finished", {"name": call.name, "call_id": call.id, "ok": False})
                    continue
                action_proposed = True

            # Execute tool
            tool_result = await tool_impl(call.arguments, turn, deps)
            result = ToolResult(ok=True, content=json.dumps(tool_result, ensure_ascii=False), data=tool_result)
            results.append(result)

            span_end = int(time.time() * 1000)
            turn.trace.spans.append(Span(
                name=f"tool:{call.name}",
                start_ms=span_start,
                dur_ms=span_end - span_start,
                ok=True,
            ))

            await turn.emit("tool_finished", {"name": call.name, "call_id": call.id, "ok": True})

        except DomainError as e:
            result = ToolResult(ok=False, content=json_error(e.code, e.message))
            results.append(result)

            span_end = int(time.time() * 1000)
            turn.trace.spans.append(Span(
                name=f"tool:{call.name}",
                start_ms=span_start,
                dur_ms=span_end - span_start,
                ok=False,
                attrs={"error_code": e.code},
            ))

            await turn.emit("tool_finished", {"name": call.name, "call_id": call.id, "ok": False, "error_code": e.code})

        except Exception as e:
            logger.exception(f"Tool {call.name} failed")
            result = ToolResult(ok=False, content=json_error("TOOL_FAILED", str(e)))
            results.append(result)

            span_end = int(time.time() * 1000)
            turn.trace.spans.append(Span(
                name=f"tool:{call.name}",
                start_ms=span_start,
                dur_ms=span_end - span_start,
                ok=False,
            ))

            await turn.emit("tool_finished", {"name": call.name, "call_id": call.id, "ok": False, "error_code": "TOOL_FAILED"})

    return results


def decide_terminal(results: list[Any], turn, deps) -> Terminal | None:
    """Decide if tools results trigger terminal per §7.7."""
    # Check decline
    for r in results:
        if r.data and r.data.get("tool") == "decline" and r.ok:
            reason = r.data.get("reason", "medical_advice")
            return Terminal(template=f"decline_{reason}")

    # Check propose_*
    for r in results:
        if r.ok and r.data and "action_id" in r.data:
            kind = r.data.get("kind")
            # Determine readback template
            if kind == "book":
                template = "readback_book"
            elif kind == "reschedule":
                template = "readback_reschedule"
            elif kind == "cancel":
                template = "readback_cancel"
            elif kind == "profile_update":
                # Check if plain or with spelling
                if r.data.get("spelling_note"):
                    template = "readback_profile"
                else:
                    template = "readback_profile_plain"
            elif kind == "forget":
                template = "readback_forget"
            else:
                template = "error_generic"

            return Terminal(template=template, action_id=r.data["action_id"], vars=r.data.get("vars", {}))

    # Check search_knowledge only with no results
    tools_used = {r.data.get("tool") if r.data else None for r in results}
    if tools_used == {"search_knowledge"} and all(r.ok and not r.data.get("sources") for r in results if r.data):
        final_state = getattr(turn, "final_state", None) or {}
        skill_spec = deps.skill_registry.get(final_state.get("skill") or "clinic_faq")
        return Terminal(template=skill_spec.abstain_template if skill_spec else "abstain")

    # Check recall_memory only with no results
    if tools_used == {"recall_memory"} and all(r.ok and not r.data.get("items") for r in results if r.data):
        return Terminal(template="memory_none")

    return None


def memory_write_allowed(state: GraphState, turn) -> bool:
    """Check if memory write should be scheduled per §8.4."""
    # Must have identified patient
    if not state.get("patient"):
        return False

    # Must have consent
    patient = state.get("patient")
    if not patient.consent_memory:
        return False

    # Skip if cancelled or error
    if turn.cancelled or turn.trace.error_code:
        return False

    # Skip if terminal route (medical, out_of_scope, handoff)
    from app.agent.router import TERMINAL_ROUTES
    if state.get("skill") in TERMINAL_ROUTES:
        return False

    # Skip safety hits
    if turn.safety_hit:
        return False

    return True


async def create_handoff(turn, deps, reason: str, history=None):
    """Create handoff record per §7.5."""
    import secrets
    from app.memory.privacy import redact_pii

    # Build transcript excerpt
    if history is not None:
        # Get last 3 turns from history, redact PII
        recent_turns = []
        for entry in history._turns[-3:]:
            user_part = redact_pii(entry.user_text) if hasattr(entry, 'user_text') else ""
            asst_part = entry.assistant_text if hasattr(entry, 'assistant_text') else ""
            recent_turns.append(f"User: {user_part}\nAssistant: {asst_part}")
        transcript_excerpt = "\n\n".join(recent_turns)
    else:
        # Fallback to current turn's user text
        transcript_excerpt = redact_pii(turn.user_text) if hasattr(turn, 'user_text') and turn.user_text else "[no transcript]"

    # Generate handoff ID: "HF" + 6 random digits
    handoff_id = "HF" + "".join(str(secrets.randbelow(10)) for _ in range(6))

    # Insert into database
    await deps.repo.insert_handoff(
        handoff_id=handoff_id,
        session_id=turn.session.session_id,
        reason=reason,
        transcript_excerpt=transcript_excerpt,
        created_at=turn.now.isoformat(),
    )

    logger.info(f"Handoff created: {handoff_id}, reason={reason}")

    # Emit event with handoff_id
    await turn.emit("handoff_created", {"handoff_id": handoff_id, "reason": reason})


def json_error(code: str, message: str) -> str:
    """Format error as JSON for tool result."""
    import json
    return json.dumps({"error": code, "message": message}, ensure_ascii=False)


import json
