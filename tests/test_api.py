# Copyright Amazon.com, Inc. or its affiliates. All Rights Reserved.
# SPDX-License-Identifier: MIT-0

"""Focused API tests for Track C human-in-the-loop decisions."""

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pytest  # noqa: E402
from fastapi import HTTPException  # noqa: E402
from pydantic import ValidationError  # noqa: E402

import api as engine_api  # noqa: E402


class FakeSimulator:
    def __init__(self):
        self.applied: list[dict] = []

    def apply_action(self, action: dict) -> None:
        self.applied.append(action)


@pytest.fixture(autouse=True)
def clear_optimizer_sessions():
    engine_api.OPT_SESSIONS.clear()
    yield
    engine_api.OPT_SESSIONS.clear()


def make_session(*, proposal: dict | None) -> tuple[str, dict]:
    sid = "decision-test"
    session = {
        "sim": FakeSimulator(),
        "week": 1,
        "max_weeks": 1,
        "log": [],
        "pending": [proposal] if proposal else [],
        "current_allocations": [
            {"channel": "Social", "budget_usd": 600.0, "share": 0.6},
            {"channel": "Video", "budget_usd": 400.0, "share": 0.4},
        ],
        "baseline_roas": 3.0,
    }
    engine_api.OPT_SESSIONS[sid] = session
    return sid, session


def shift_proposal() -> dict:
    return {
        "type": "budget_shift",
        "from_channel": "Social",
        "to_channel": "Video",
        "amount_usd": 100.0,
        "week": 1,
        "trigger": "-25% vs forecast",
        "reasoning": "Social is underperforming while Video is stronger.",
    }


def test_decision_schema_rejects_unknown_action_and_reason():
    with pytest.raises(ValidationError):
        engine_api.Decision(decision="skip")
    with pytest.raises(ValidationError):
        engine_api.Decision(decision="approve", reason_code="because")


def test_proposal_decision_requires_reason_without_advancing_state():
    sid, session = make_session(proposal=shift_proposal())

    with pytest.raises(HTTPException) as exc:
        engine_api.optimizer_decision(sid, engine_api.Decision(decision="approve"))

    assert exc.value.status_code == 400
    assert session["week"] == 1
    assert session["log"] == []
    assert session["pending"]
    assert session["sim"].applied == []


def test_approved_proposal_records_reason_and_applies_action():
    proposal = shift_proposal()
    sid, session = make_session(proposal=proposal)

    response = engine_api.optimizer_decision(
        sid,
        engine_api.Decision(
            decision="approve",
            reason_code="destination_outperforming",
        ),
    )

    assert response["finished"] is True
    assert session["sim"].applied == [proposal]
    assert session["log"] == [{
        "week": 1,
        "decision": "approved",
        "proposal": proposal,
        "reason_code": "destination_outperforming",
    }]
    assert session["current_allocations"][0]["budget_usd"] == 500.0
    assert session["current_allocations"][1]["budget_usd"] == 500.0


def test_rejected_proposal_records_reason_without_applying_action():
    proposal = shift_proposal()
    sid, session = make_session(proposal=proposal)
    original_allocations = [dict(allocation) for allocation in session["current_allocations"]]

    response = engine_api.optimizer_decision(
        sid,
        engine_api.Decision(
            decision="reject",
            reason_code="insufficient_evidence",
        ),
    )

    assert response["finished"] is True
    assert session["sim"].applied == []
    assert session["current_allocations"] == original_allocations
    assert session["log"] == [{
        "week": 1,
        "decision": "rejected",
        "proposal": proposal,
        "reason_code": "insufficient_evidence",
    }]


def test_no_proposal_advances_without_a_reason():
    sid, session = make_session(proposal=None)

    response = engine_api.optimizer_decision(
        sid,
        engine_api.Decision(decision="approve"),
    )

    assert response["finished"] is True
    assert session["log"] == [{
        "week": 1,
        "decision": "no_proposal",
        "proposal": None,
    }]


def test_run_request_constraints_follow_the_constraints_model():
    """Track A step 5 adds a sidebar control that sends a new constraint field. The
    request must accept the field and _brief_from must hand it to Constraints without
    an api.py edit; fields Constraints does not declare are ignored, not rejected."""
    req = engine_api.RunRequest.model_validate({
        "preset": "trailpeak",
        "max_channel_share": 0.5,
        "require_retargeting": False,
        "not_a_constraint": "ignored",
    })
    brief = engine_api._brief_from(req)
    assert brief.constraints.max_channel_share == 0.5
    assert brief.constraints.require_retargeting is False
    assert "not_a_constraint" not in brief.constraints.model_dump()
    assert req.model_dump()["not_a_constraint"] == "ignored"  # kept for the run log


def test_run_request_can_skip_the_dsp_launch():
    """The sidebar's "Launch on the DSP" toggle: on by default, and off
    means the pipeline ends after the agents with no activation at all."""
    from marketing_engine.pipeline import run_pipeline

    assert engine_api.RunRequest().activate is True
    req = engine_api.RunRequest.model_validate({"preset": "trailpeak", "activate": False})
    result = run_pipeline(engine_api._brief_from(req), offline=True, activate=req.activate)
    assert result.activation is None
    assert {t.agent for t in result.traces} == {"planner", "media_buyer", "analyst", "creative"}


def test_regen_request_carries_the_picked_variant():
    assert engine_api.RegenCreative().selected_variant == 0
    assert engine_api.RegenCreative.model_validate({"selected_variant": 2}).selected_variant == 2


def test_run_request_bounds_still_come_from_constraints():
    """Constraints' Field bounds, not the request model, reject out-of-range values."""
    req = engine_api.RunRequest.model_validate({"preset": "trailpeak", "max_channel_share": 0.05})
    with pytest.raises(ValidationError):
        engine_api._brief_from(req)
