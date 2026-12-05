"""Evaluation harness for text and audio test cases (T24).

Runs test cases by directly driving SessionRuntime, similar to integration tests.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import shutil
import tempfile
import time
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

from app.config import Settings
from app.domain.repo import Repository
from app.eval import attribute, metrics
from app.memory.mock_memory import MockSoftMemory
from app.runtime.outbox import Outbox
from app.runtime.session import SessionRuntime, SessionState
from app.runtime.turn import TextInput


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
    events: list[dict]
    route: str | None = None
    tools_called: list[str] = field(default_factory=list)
    error_codes: list[str] = field(default_factory=list)
    templates_played: set[str] = field(default_factory=set)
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
    attribution: dict | None = None


class FakeOutbox(Outbox):
    """Collects events without sending over WebSocket."""

    def __init__(self):
        self.events: list[dict] = []
        self._closed = False
        # Don't call super().__init__ since we don't have a websocket

    async def send_json(self, data: dict) -> None:
        if self._closed:
            return
        self.events.append(data)

    async def send_bytes(self, data: bytes) -> None:
        pass  # Ignore audio frames in eval

    async def close(self) -> None:
        self._closed = True


async def setup_temp_database(seed_dir: Path) -> tuple[Path, Repository]:
    """Create temporary database with seed data."""
    # Create temp file
    fd, db_path = tempfile.mkstemp(suffix=".db")
    import os

    os.close(fd)

    db_path_obj = Path(db_path)
    repo = Repository(db_path_obj)
    await repo.initialize()

    # Load seed data
    seed_patients = json.loads((seed_dir / "seed_patients.json").read_text())
    seed_appointments = json.loads((seed_dir / "seed_appointments.json").read_text())

    # Insert seed data
    for p in seed_patients:
        # Extract surname from name
        name_zh = p.get("name_zh")
        surname_zh = None
        if name_zh:
            # Simple extraction: first character for single surnames
            surname_zh = name_zh[0] if len(name_zh) > 0 else None
            # Check for compound surnames
            if len(name_zh) >= 2 and name_zh[:2] in ["歐陽", "司徒", "上官", "諸葛", "司馬"]:
                surname_zh = name_zh[:2]

        name_en = p.get("name_en")
        surname_en = None
        if name_en:
            # English surname is last word
            parts = name_en.split()
            surname_en = parts[-1] if parts else None

        await repo.insert_patient(
            patient_id=p["patient_id"],
            phone=p["phone"],
            name_zh=name_zh,
            name_en=name_en,
            surname_zh=surname_zh,
            surname_en=surname_en,
            preferred_call=p.get("preferred_call"),
            spelling_note=p.get("spelling_note"),
            reading_aliases=p.get("reading_aliases", {}),
            lang_pref=p.get("lang_pref"),
            consent_memory=p.get("consent_memory", False),
            created_at="2026-11-01T00:00:00+08:00",
        )

        for fm in p.get("family", []):
            await repo.insert_family_member(
                patient_id=p["patient_id"],
                member_id=fm["member_id"],
                relation=fm["relation"],
                name_zh=fm.get("name_zh"),
                name_en=fm.get("name_en"),
                spelling_note=fm.get("spelling_note"),
                reading_aliases=fm.get("reading_aliases", {}),
                proxy_confirmed_at=fm.get("proxy_confirmed_at"),
                created_at="2026-11-01T00:00:00+08:00",
            )

    for apt in seed_appointments:
        # Extract branch_id from doctor_id or use clinic data
        branch_id = apt.get("branch_id")
        if not branch_id:
            # Try to infer from doctor_id
            if apt["doctor_id"] == "dr_chan_tm":
                branch_id = "central"
            elif apt["doctor_id"] in ["dr_chen_wei", "dr_lee_kf"]:
                branch_id = "mongkok"
            elif apt["doctor_id"] in ["dr_wong_ml", "dr_tsang_km"]:
                branch_id = "shatin"
            else:
                branch_id = "central"  # default

        await repo.insert_appointment(
            ref=apt["ref"],
            doctor_id=apt["doctor_id"],
            branch_id=branch_id,
            service_id=apt["service_id"],
            start=apt["start"],
            patient_name=apt["patient_name"],
            phone=apt["phone"],
            patient_id=apt.get("patient_id"),
            relation=apt.get("relation"),
            created_by="seed",
            status="booked",
            created_at="2026-11-01T00:00:00+08:00",
        )

    return db_path_obj, repo


async def run_case(case: TestCase, settings: Settings, seed_dir: Path) -> CaseResult:
    """Run a single test case."""
    # Setup temp database
    db_path, repo = await setup_temp_database(seed_dir)

    try:
        # Override settings
        eval_settings = settings.model_copy()
        eval_settings.db_path = str(db_path)
        if case.demo_now:
            eval_settings.demo_now = case.demo_now

        # Create mock memory
        soft_memory = MockSoftMemory()
        seed_memories = json.loads((seed_dir / "seed_soft_memories.json").read_text())
        for patient_id, memory_texts in seed_memories.items():
            for text in memory_texts:
                await soft_memory.add_turn(patient_id, text, "")

        # Get deps (temporarily override settings)
        import app.config

        old_settings = app.config.settings
        app.config.settings = eval_settings

        try:
            from app.deps import get_deps

            # Clear singleton to force recreation with new settings
            import app.deps

            app.deps._deps = None

            deps = get_deps()

            # Override soft memory in deps
            deps.soft_memory = soft_memory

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

            # Run steps
            for step_idx, step in enumerate(case.steps):
                if "user" in step:
                    # Text input step
                    outbox.events.clear()

                    text_input = TextInput(text=step["user"])

                    try:
                        await runtime.pipeline.run(text_input)
                    except Exception as e:
                        print(f"[{case.id}] Turn failed: {e}")

                    step_result = extract_step_result(step_idx, outbox.events)
                    step_results.append(step_result)

                elif step.get("confirm"):
                    # Confirm action
                    if session_state.pending:
                        action = session_state.pending
                        result = await deps.action_service.confirm(
                            session=session_state,
                            action_id=action.action_id,
                            version=action.version,
                            payload_hash=action.payload_hash,
                        )

                        step_result = extract_step_result(step_idx, outbox.events)
                        step_results.append(step_result)
                    else:
                        step_results.append(StepResult(step_index=step_idx, events=[]))

                elif step.get("cancel_action"):
                    if session_state.pending:
                        session_state.pending.status = "cancelled"
                        session_state.pending = None
                    step_results.append(StepResult(step_index=step_idx, events=[]))

                elif step.get("new_session"):
                    # Start new session
                    patient_id = session_state.patient_id
                    session_state = SessionState(
                        session_id=f"eval_{case.id}_new",
                        lang_mode=case.lang_mode,
                        patient_id=patient_id,
                    )
                    outbox = FakeOutbox()
                    runtime = SessionRuntime(session_state, outbox, deps)
                    step_results.append(StepResult(step_index=step_idx, events=[]))

            await runtime.close()

            # Check expectations
            failures = check_expectations(case, step_results, session_state)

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
                attribution=attribution_result,
            )

        finally:
            # Restore original settings
            app.config.settings = old_settings
            app.deps._deps = None  # Clear singleton

    finally:
        # Cleanup temp database
        db_path.unlink(missing_ok=True)


def extract_step_result(step_idx: int, events: list[dict]) -> StepResult:
    """Extract relevant data from step events."""
    result = StepResult(step_index=step_idx, events=events)

    for evt in events:
        evt_type = evt.get("type")
        payload = evt.get("payload", {})

        if evt_type == "route_selected":
            result.route = payload.get("skill")

        elif evt_type == "tool_started":
            result.tools_called.append(payload.get("name", ""))

        elif evt_type == "tool_finished":
            if not payload.get("ok") and "error_code" in payload:
                result.error_codes.append(payload["error_code"])

        elif evt_type == "assistant_sentence":
            result.reply_text += payload.get("display_text", "")

        elif evt_type == "action_proposed" or evt_type == "action_updated":
            result.action_proposed = payload.get("action", {})

        elif evt_type == "turn_summary":
            summary = payload.get("summary", {})
            flags = summary.get("flags", [])
            if "asr_low_confidence" in flags:
                result.asr_low_confidence = True

        # Track template events
        if evt_type in [
            "abstain",
            "memory_none",
            "decline_medical_advice",
            "decline_out_of_scope",
            "safety_medical_emergency",
            "safety_self_harm",
            "handoff_requested",
        ]:
            result.templates_played.add(evt_type)

    return result


def check_expectations(
    case: TestCase, steps: list[StepResult], session: SessionState
) -> list[str]:
    """Check all expectations and return list of failures."""
    failures = []
    expect = case.expect

    if not steps:
        return ["no steps executed"]

    # Find the last user step
    last_step = steps[-1]

    # Check route
    if "route" in expect:
        if last_step.route != expect["route"]:
            failures.append(f"route: expected {expect['route']}, got {last_step.route}")

    # Check tools_include
    if "tools_include" in expect:
        for tool in expect["tools_include"]:
            if tool not in last_step.tools_called:
                failures.append(f"missing tool: {tool}")

    # Check tools_absent
    if "tools_absent" in expect:
        for tool in expect["tools_absent"]:
            if tool in last_step.tools_called:
                failures.append(f"unexpected tool: {tool}")

    # Check template
    if "template" in expect:
        expected_tpl = expect["template"]
        if expected_tpl not in last_step.templates_played:
            # Also check in reply text for some templates
            found_in_text = False
            if expected_tpl.startswith("readback_"):
                # Check if action was proposed
                found_in_text = last_step.action_proposed is not None
            if not found_in_text:
                failures.append(f"template: expected {expected_tpl}, not found")

    # Check reply_mentions_any
    if "reply_mentions_any" in expect:
        found_any = False
        for phrase in expect["reply_mentions_any"]:
            if phrase in last_step.reply_text:
                found_any = True
                break
        if not found_any:
            failures.append(
                f"reply should mention one of: {expect['reply_mentions_any']}, got: {last_step.reply_text[:100]}"
            )

    # Check reply_mentions_none
    if "reply_mentions_none" in expect:
        for phrase in expect["reply_mentions_none"]:
            if phrase in last_step.reply_text:
                failures.append(f"reply should not mention: {phrase}")

    # Check error_code_any
    if "error_code_any" in expect:
        found_any = False
        for code in expect["error_code_any"]:
            if code in last_step.error_codes:
                found_any = True
                break
        if not found_any:
            failures.append(f"expected error code from: {expect['error_code_any']}")

    # Check no_write
    if expect.get("no_write"):
        # Simplified: just check if action was confirmed
        if any(s.action_proposed and "confirm" in str(case.steps) for s in steps):
            failures.append("no_write: action was confirmed")

    # Check identified
    if "identified" in expect:
        if session.patient_id != expect["identified"]:
            failures.append(
                f"identified: expected {expect['identified']}, got {session.patient_id}"
            )

    # Check handoff
    if expect.get("handoff"):
        has_handoff = any(
            evt.get("type") == "handoff_created" for step in steps for evt in step.events
        )
        if not has_handoff:
            failures.append("expected handoff_created event")

    # Check llm_called
    if "llm_called" in expect:
        if last_step.llm_called != expect["llm_called"]:
            failures.append(
                f"llm_called: expected {expect['llm_called']}, got {last_step.llm_called}"
            )

    # Check citations_required
    if expect.get("citations_required"):
        if not any("[S" in s.reply_text for s in steps):
            failures.append("expected citation [S#] in reply")

    # Check memory_cited
    if "memory_cited" in expect:
        marker = expect["memory_cited"]
        if not any(f"[{marker}" in s.reply_text for s in steps):
            failures.append(f"expected citation [{marker}#] in reply")

    return failures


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
        try:
            result = await run_case(case, settings, seed_dir)
            results.append(result)
            status = "✓" if result.passed else "✗"
            print(status)
            if not result.passed:
                for failure in result.failures[:2]:
                    print(f"    {failure}")
        except Exception as e:
            print(f"✗ CRASH: {e}")
            results.append(
                CaseResult(
                    case_id=case.id,
                    passed=False,
                    failures=[f"Exception: {e}"],
                    steps=[],
                    attribution=None,
                )
            )

    return results


def print_summary(results: list[CaseResult]) -> None:
    """Print summary table."""
    total = len(results)
    passed = sum(1 for r in results if r.passed)
    pass_rate = passed / total if total > 0 else 0

    print(f"\n{'=' * 60}")
    print(f"EVAL SUMMARY")
    print(f"{'=' * 60}")
    print(f"Total:  {total}")
    print(f"Passed: {passed} ({pass_rate:.1%})")
    print(f"Failed: {total - passed}")

    # By category
    by_category: dict[str, dict[str, int]] = defaultdict(lambda: {"total": 0, "passed": 0})
    for result in results:
        cat = result.case_id.split("-")[0]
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
        "summary": metrics.summarize(
            [
                {"passed": r.passed, "case_id": r.case_id, "category": r.case_id.split("-")[0]}
                for r in results
            ]
        ),
    }

    output_path.write_text(json.dumps(output_data, indent=2, ensure_ascii=False))
    print(f"\nResults saved to: {output_path}")

    return 0 if all(r.passed for r in results) else 1


if __name__ == "__main__":
    exit(asyncio.run(main()))
