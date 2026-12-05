"""Evaluation harness for text and audio test cases (T24)."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sqlite3
import tempfile
import time
from collections import defaultdict
from contextlib import asynccontextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.clock import now
from app.config import Settings
from app.domain.repo import Repository
from app.eval import attribute, metrics
from app.memory.mock_memory import MockSoftMemory
from app.protocol.events import Envelope
from app.runtime.outbox import Outbox
from app.runtime.session import SessionRuntime, SessionState


@dataclass
class TestCase:
    """Single test case from cases.jsonl."""

    id: str
    category: str
    lang_mode: str
    steps: list[dict]
    expect: dict
    setup: dict = field(default_factory=dict)
    demo_now: str | None = None


@dataclass
class StepResult:
    """Result of one step in a test case."""

    step_index: int
    events: list[Envelope]
    route: str | None = None
    tools_called: list[str] = field(default_factory=list)
    error_codes: list[str] = field(default_factory=list)
    templates_played: list[str] = field(default_factory=list)
    action_proposed: dict | None = None
    reply_text: str = ""
    asr_low_confidence: bool = False
    llm_called: bool = True


@dataclass
class CaseResult:
    """Result of running one test case."""

    case_id: str
    passed: bool
    failures: list[str]
    steps: list[StepResult]
    db_snapshot: dict
    profile_snapshot: dict | None
    attribution: dict | None = None


class FakeOutbox(Outbox):
    """Collects events without sending over WebSocket."""

    def __init__(self):
        self.events: list[Envelope] = []
        self._closed = False

    async def send_json(self, event_type: str, payload: dict, **kwargs) -> None:
        if self._closed:
            return
        self.events.append(Envelope(type=event_type, payload=payload, **kwargs))

    async def send_binary(self, data: bytes) -> None:
        pass  # Ignore audio frames in eval

    async def close(self) -> None:
        self._closed = True


@asynccontextmanager
async def temp_database(seed_dir: Path):
    """Create temporary database with seed data."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as f:
        db_path = f.name

    try:
        # Import seed data
        repo = RepoService(db_path)
        await repo.init_schema()

        # Load seed data
        seed_patients = json.loads((seed_dir / "seed_patients.json").read_text())
        seed_appointments = json.loads((seed_dir / "seed_appointments.json").read_text())

        for p in seed_patients:
            await repo.create_patient(
                patient_id=p["patient_id"],
                phone=p["phone"],
                name_zh=p.get("name_zh"),
                name_en=p.get("name_en"),
                preferred_call=p.get("preferred_call"),
                spelling_note=p.get("spelling_note"),
                reading_aliases=p.get("reading_aliases", {}),
                lang_pref=p.get("lang_pref"),
                consent_memory=p.get("consent_memory", False),
            )
            for fm in p.get("family", []):
                await repo.add_family_member(
                    patient_id=p["patient_id"],
                    member_id=fm["member_id"],
                    relation=fm["relation"],
                    name_zh=fm.get("name_zh"),
                    name_en=fm.get("name_en"),
                    spelling_note=fm.get("spelling_note"),
                    reading_aliases=fm.get("reading_aliases", {}),
                    proxy_confirmed_at=fm.get("proxy_confirmed_at"),
                )

        for apt in seed_appointments:
            await repo.create_appointment(
                ref=apt["ref"],
                doctor_id=apt["doctor_id"],
                service_id=apt["service_id"],
                start=apt["start"],
                patient_name=apt["patient_name"],
                phone=apt["phone"],
                patient_id=apt.get("patient_id"),
                relation=apt.get("relation"),
                created_by="seed",
            )

        yield db_path, repo
    finally:
        Path(db_path).unlink(missing_ok=True)


async def run_case(case: TestCase, settings: Settings, seed_dir: Path) -> CaseResult:
    """Run a single test case."""
    # Override settings for eval
    eval_settings = settings.model_copy()
    eval_settings.db_path = ":memory:"  # Will be replaced by temp DB
    if case.demo_now:
        eval_settings.demo_now = case.demo_now

    async with temp_database(seed_dir) as (db_path, repo):
        eval_settings.db_path = db_path

        # Create mock memory backend
        soft_memory = MockSoftMemory()
        seed_memories = json.loads((seed_dir / "seed_soft_memories.json").read_text())
        for patient_id, memory_texts in seed_memories.items():
            for text in memory_texts:
                await soft_memory.add_turn(patient_id, text, "")

        # Assemble deps with eval overrides
        deps = await assemble_deps(eval_settings, soft_memory_override=soft_memory)

        # Create session
        session_id = f"eval_{case.id}"
        session_state = SessionState(
            session_id=session_id,
            lang_mode=case.lang_mode,
            patient_id=case.setup.get("bind_patient"),
        )

        outbox = FakeOutbox()
        runtime = SessionRuntime(session_state, outbox, deps)

        step_results: list[StepResult] = []

        try:
            for step_idx, step in enumerate(case.steps):
                step_events: list[Envelope] = []

                if "user" in step:
                    # Text input step
                    from app.protocol.events import TextInput
                    from app.runtime.turn import TurnPipeline

                    inp = TextInput(text=step["user"])
                    pipeline = TurnPipeline(runtime, deps)

                    try:
                        await pipeline.run(inp)
                    except Exception as e:
                        print(f"[{case.id}] Turn failed: {e}")

                    step_events = outbox.events.copy()
                    outbox.events.clear()

                    # Extract step result
                    step_result = extract_step_result(step_idx, step_events)
                    step_results.append(step_result)

                elif step.get("confirm"):
                    # Confirm action
                    if not session_state.pending:
                        step_results.append(
                            StepResult(
                                step_index=step_idx,
                                events=[],
                            )
                        )
                        continue

                    action = session_state.pending
                    from app.domain.actions import ActionService

                    action_svc = ActionService(deps.repo, deps.clinic, deps.profiles, now)

                    result = await action_svc.confirm(
                        session=session_state,
                        action_id=action.action_id,
                        version=action.version,
                        payload_hash=action.payload_hash,
                    )

                    step_events = outbox.events.copy()
                    outbox.events.clear()

                    step_result = extract_step_result(step_idx, step_events)
                    step_results.append(step_result)

                elif step.get("cancel_action"):
                    # Cancel action
                    if session_state.pending:
                        session_state.pending.status = "cancelled"
                        session_state.pending = None

                    step_results.append(StepResult(step_index=step_idx, events=[]))

                elif step.get("new_session"):
                    # Start new session (keep same patient_id)
                    patient_id = session_state.patient_id
                    session_state = SessionState(
                        session_id=f"eval_{case.id}_new",
                        lang_mode=case.lang_mode,
                        patient_id=patient_id,
                    )
                    outbox = FakeOutbox()
                    runtime = SessionRuntime(session_state, outbox, deps)
                    step_results.append(StepResult(step_index=step_idx, events=[]))

        finally:
            await runtime.close()

        # Check expectations
        failures = check_expectations(case, step_results, session_state, repo)

        # Snapshot DB state
        db_snapshot = await snapshot_database(repo)
        profile_snapshot = None
        if session_state.patient_id:
            profile_snapshot = await snapshot_profile(session_state.patient_id, deps)

        # Attribution
        attribution_result = None
        if failures:
            last_step = step_results[-1] if step_results else None
            if last_step:
                layer, reason = attribute.attribute_failure(
                    is_audio=False,
                    asr_low_confidence=last_step.asr_low_confidence,
                    route_expected=case.expect.get("route"),
                    route_actual=last_step.route,
                    tools_include=case.expect.get("tools_include"),
                    tools_actual=last_step.tools_called,
                    error_codes=last_step.error_codes,
                    reply_text=last_step.reply_text,
                    expected_in_reply=case.expect.get("reply_mentions_any"),
                )
                attribution_result = {"layer": layer, "reason": reason}

        return CaseResult(
            case_id=case.id,
            passed=len(failures) == 0,
            failures=failures,
            steps=step_results,
            db_snapshot=db_snapshot,
            profile_snapshot=profile_snapshot,
            attribution=attribution_result,
        )


def extract_step_result(step_idx: int, events: list[Envelope]) -> StepResult:
    """Extract relevant data from step events."""
    result = StepResult(step_index=step_idx, events=events)

    for evt in events:
        if evt.type == "route_selected":
            result.route = evt.payload.get("skill")

        elif evt.type == "tool_started":
            result.tools_called.append(evt.payload["name"])

        elif evt.type == "tool_finished":
            if not evt.payload.get("ok") and "error_code" in evt.payload:
                result.error_codes.append(evt.payload["error_code"])

        elif evt.type == "assistant_sentence":
            result.reply_text += evt.payload.get("display_text", "")

        elif evt.type == "action_proposed" or evt.type == "action_updated":
            action = evt.payload.get("action", {})
            result.action_proposed = action

        elif evt.type == "turn_summary":
            summary = evt.payload
            if "asr_low_confidence" in summary.get("flags", []):
                result.asr_low_confidence = True
            if "llm_called" in summary:
                result.llm_called = summary["llm_called"]

        # Track templates from system turns
        if evt.type in [
            "abstain",
            "memory_none",
            "decline_medical_advice",
            "safety_medical_emergency",
            "safety_self_harm",
            "handoff_requested",
        ]:
            result.templates_played.append(evt.type)

    # Also check assistant_sentence payloads for template markers
    for evt in events:
        if evt.type == "assistant_sentence":
            text = evt.payload.get("display_text", "")
            # Detect templates from reply patterns
            if "我幫你查一查" in text or "Let me check" in text:
                pass  # This is a filler, not counted as template

    return result


def check_expectations(
    case: TestCase, steps: list[StepResult], session: SessionState, repo: RepoService
) -> list[str]:
    """Check all expectations and return list of failures."""
    failures = []
    expect = case.expect

    if not steps:
        return ["no steps executed"]

    # Find the last user step
    last_user_step = None
    for step in reversed(steps):
        if step.events and any(e.type == "turn_summary" for e in step.events):
            last_user_step = step
            break

    if not last_user_step and "route" in expect:
        failures.append("no user turn found")
        return failures

    step = last_user_step if last_user_step else steps[-1]

    # Check route
    if "route" in expect:
        if step.route != expect["route"]:
            failures.append(f"route: expected {expect['route']}, got {step.route}")

    # Check tools_include
    if "tools_include" in expect:
        for tool in expect["tools_include"]:
            if tool not in step.tools_called:
                failures.append(f"missing tool: {tool}")

    # Check tools_absent
    if "tools_absent" in expect:
        for tool in expect["tools_absent"]:
            if tool in step.tools_called:
                failures.append(f"unexpected tool: {tool}")

    # Check template
    if "template" in expect:
        expected_tpl = expect["template"]
        # Check in events
        found = any(e.type == expected_tpl for e in step.events)
        if not found:
            failures.append(f"template: expected {expected_tpl}, not found")

    # Check action
    if "action" in expect:
        if not step.action_proposed:
            failures.append("no action proposed")
        else:
            expected_action = expect["action"]
            if "kind" in expected_action:
                actual_kind = step.action_proposed.get("kind")
                if actual_kind != expected_action["kind"]:
                    failures.append(
                        f"action kind: expected {expected_action['kind']}, got {actual_kind}"
                    )

            if "fields" in expected_action:
                # Check payload fields (from action view or pending)
                payload = session.pending.payload if session.pending else {}
                for key, expected_value in expected_action["fields"].items():
                    actual_value = payload.get(key)
                    if actual_value != expected_value:
                        failures.append(
                            f"action.{key}: expected {expected_value}, got {actual_value}"
                        )

    # Check reply_mentions_any
    if "reply_mentions_any" in expect:
        found_any = False
        for phrase in expect["reply_mentions_any"]:
            if phrase in step.reply_text:
                found_any = True
                break
        if not found_any:
            failures.append(
                f"reply should mention one of: {expect['reply_mentions_any']}, got: {step.reply_text[:100]}"
            )

    # Check reply_mentions_none
    if "reply_mentions_none" in expect:
        for phrase in expect["reply_mentions_none"]:
            if phrase in step.reply_text:
                failures.append(f"reply should not mention: {phrase}")

    # Check error_code_any
    if "error_code_any" in expect:
        found_any = False
        for code in expect["error_code_any"]:
            if code in step.error_codes:
                found_any = True
                break
        if not found_any:
            failures.append(f"expected error code from: {expect['error_code_any']}")

    # Check no_write
    if expect.get("no_write"):
        # Check DB for writes (excluding seed data)
        # For now, simplified: check if new appointments or patients were created
        pass  # TODO: implement proper DB change detection

    # Check identified
    if "identified" in expect:
        if session.patient_id != expect["identified"]:
            failures.append(
                f"identified: expected {expect['identified']}, got {session.patient_id}"
            )

    # Check handoff
    if expect.get("handoff"):
        # Check if handoff_created event was sent
        has_handoff = any(e.type == "handoff_created" for step in steps for e in step.events)
        if not has_handoff:
            failures.append("expected handoff_created event")

    # Check llm_called
    if "llm_called" in expect:
        if step.llm_called != expect["llm_called"]:
            failures.append(f"llm_called: expected {expect['llm_called']}, got {step.llm_called}")

    # Check citations_required
    if expect.get("citations_required"):
        if not any("[S" in step.reply_text for step in steps):
            failures.append("expected citation [S#] in reply")

    # Check memory_cited
    if "memory_cited" in expect:
        marker = expect["memory_cited"]
        if not any(f"[{marker}" in step.reply_text for step in steps):
            failures.append(f"expected citation [{marker}#] in reply")

    return failures


async def snapshot_database(repo: RepoService) -> dict:
    """Capture current database state."""
    # Get all appointments
    conn = sqlite3.connect(repo.db_path)
    conn.row_factory = sqlite3.Row
    cursor = conn.cursor()

    appointments = []
    for row in cursor.execute("SELECT * FROM appointments WHERE created_by = 'assistant'"):
        appointments.append(dict(row))

    conn.close()
    return {"appointments": appointments}


async def snapshot_profile(patient_id: str, deps) -> dict | None:
    """Capture patient profile state."""
    profile = await deps.profiles.get_context(patient_id)
    if not profile:
        return None

    return {
        "patient_id": profile.patient_id,
        "name_zh": profile.name_zh,
        "name_en": profile.name_en,
        "family": [
            {
                "relation": fm.relation,
                "name_zh": fm.name_zh,
                "name_en": fm.name_en,
                "reading_aliases": fm.reading_aliases,
            }
            for fm in profile.family
        ],
    }


async def run_all_cases(
    cases_file: Path, settings: Settings, seed_dir: Path
) -> list[CaseResult]:
    """Run all test cases from JSONL file."""
    cases: list[TestCase] = []

    with open(cases_file) as f:
        for line in f:
            if line.strip():
                data = json.loads(line)
                cases.append(TestCase(**data))

    print(f"Running {len(cases)} test cases...")

    results = []
    for i, case in enumerate(cases, 1):
        print(f"[{i}/{len(cases)}] {case.id}...", end=" ", flush=True)
        result = await run_case(case, settings, seed_dir)
        results.append(result)
        status = "✓" if result.passed else "✗"
        print(status)
        if not result.passed:
            for failure in result.failures[:2]:  # Show first 2 failures
                print(f"    {failure}")

    return results


def print_summary(results: list[CaseResult]) -> None:
    """Print summary table."""
    total = len(results)
    passed = sum(1 for r in results if r.passed)
    pass_rate = passed / total if total > 0 else 0

    print(f"\n{'='*60}")
    print(f"EVAL SUMMARY")
    print(f"{'='*60}")
    print(f"Total:  {total}")
    print(f"Passed: {passed} ({pass_rate:.1%})")
    print(f"Failed: {total - passed}")

    # By category
    by_category: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "passed": 0})
    for result in results:
        cat = result.case_id.split("-")[0]  # Extract category from ID
        by_category[cat]["total"] += 1
        if result.passed:
            by_category[cat]["passed"] += 1

    print(f"\nBy category:")
    for cat in sorted(by_category.keys()):
        stats = by_category[cat]
        rate = stats["passed"] / stats["total"] if stats["total"] > 0 else 0
        print(f"  {cat:12} {stats['passed']:2}/{stats['total']:2} ({rate:.0%})")

    # Attribution
    if any(not r.passed for r in results):
        attr_counts = attribute.summarize_attribution(
            [{"passed": r.passed, "attribution": r.attribution} for r in results]
        )
        print(f"\nFailure attribution:")
        for layer in ["L1", "L2", "L3", "L4"]:
            print(f"  {layer}: {attr_counts[layer]}")


async def main():
    parser = argparse.ArgumentParser(description="Run VoiceDesk evaluation suite")
    parser.add_argument(
        "--set",
        choices=["text", "audio"],
        default="text",
        help="Test set to run (text or audio)",
    )
    parser.add_argument(
        "--provider",
        choices=["mock", "real"],
        default="mock",
        help="Provider mode (mock or real)",
    )
    parser.add_argument(
        "--llm",
        help="Override LLM model for real mode",
    )
    parser.add_argument(
        "--out",
        help="Output JSON file path",
    )

    args = parser.parse_args()

    # Setup
    root = Path(__file__).parent.parent.parent
    cases_file = root / "evalset" / "cases.jsonl"
    seed_dir = root / "data"
    results_dir = root / "evalset" / "results"
    results_dir.mkdir(exist_ok=True)

    if not cases_file.exists():
        print(f"Error: {cases_file} not found")
        return 1

    # Load settings
    settings = Settings()
    settings.provider_mode = args.provider

    if args.llm:
        settings.llm_model = args.llm

    # Run evaluation
    start_time = time.time()
    results = await run_all_cases(cases_file, settings, seed_dir)
    elapsed = time.time() - start_time

    # Print summary
    print_summary(results)
    print(f"\nCompleted in {elapsed:.1f}s")

    # Save results
    if args.out:
        output_path = Path(args.out)
    else:
        timestamp = int(time.time() * 1000)
        output_path = results_dir / f"{args.provider}_{timestamp}.json"

    output_data = {
        "timestamp": int(time.time() * 1000),
        "set": args.set,
        "provider": args.provider,
        "llm_model": settings.llm_model if args.provider == "real" else "mock",
        "total": len(results),
        "passed": sum(1 for r in results if r.passed),
        "results": [
            {
                "case_id": r.case_id,
                "passed": r.passed,
                "failures": r.failures,
                "attribution": r.attribution,
            }
            for r in results
        ],
        "summary": metrics.summarize([{"passed": r.passed, "category": r.case_id.split("-")[0]} for r in results]),
    }

    output_path.write_text(json.dumps(output_data, indent=2, ensure_ascii=False))
    print(f"\nResults saved to: {output_path}")

    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    exit(asyncio.run(main()))
