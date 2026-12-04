# Copyright (c) 2024-2026 CryptaCount, Inc.
# SPDX-License-Identifier: MIT
"""Score explanation (scoreBreakdown, notAnalyzed, thresholds) of a screening response, and the read-only threshold calls."""

from __future__ import annotations

import copy
from typing import Any

import httpx

from cryptascreen.types import (
    NotAnalyzedItem,
    ScoreBreakdown,
    ScoreThresholdAuditPage,
    ScoreThresholdSettings,
    ScreenAddressRequest,
    ScreeningResponse,
    ThresholdsApplied,
)

from .conftest import TEST_ADDRESS, Recorder, make_client

SAMPLE: dict[str, Any] = {
    "address": TEST_ADDRESS,
    "chain": "ethereum",
    "coverage": "COVERED",
    "riskScore": 45,
    "riskLevel": "MEDIUM",
    "sanctionsMatch": False,
    "flags": [],
    "screenedAt": "2026-12-04T09:00:00Z",
    "cacheHit": False,
    "breakdownVersion": "1",
    "thresholdOutcome": "REVIEW",
    "thresholdOutcomeReason": "SCORE_AT_OR_ABOVE_REVIEW",
    "thresholds": {"reviewAt": 40, "blockAt": 70, "source": "DEFAULT", "version": 0, "future": 1},
    "notAnalyzed": [
        {
            "layer": "ON_CHAIN",
            "capability": "PRICES",
            "reason": "CAPABILITY_MISSING",
            "textKey": "score.notAnalyzed.capability_missing",
        },
        {"layer": "THREAT_INTEL", "capability": None, "reason": "NOT_CONFIGURED"},
    ],
    "scoreBreakdown": {
        "method": "INDICATOR_SUM",
        "riskScore": 45,
        "layers": [
            {
                "layer": "ENTITY_LABELS",
                "status": "COMPLETE",
                "statusReason": None,
                "counted": True,
                "findings": 1,
                "rawPoints": 50,
                "contribution": 45,
                "capped": True,
                "cappedBy": ["ADVERSE_CAP"],
                "reasons": [
                    {
                        "code": "ENTITY_MIXER",
                        "flagType": "ENTITY",
                        "points": 50,
                        "counted": True,
                        "contextOnly": False,
                        "textKey": "score.reason.entity_mixer",
                        "params": {"category": "MIXER", "hops": 1},
                        "futureReasonField": True,
                    }
                ],
            },
            {
                "layer": "ON_CHAIN",
                "status": "NOT_ANALYZED",
                "statusReason": "CAPABILITY_MISSING",
                "counted": False,
                "findings": 0,
                "rawPoints": 0,
                "contribution": 0,
                "capped": False,
                "cappedBy": [],
                "reasons": [],
            },
        ],
        "arithmetic": {
            "formula": "sum",
            "adverseRaw": 50,
            "adverseCap": 45,
            "adverseApplied": 45,
            "contextRaw": 0,
            "contextCap": 10,
            "contextApplied": 0,
            "indicatorTotal": 45,
            "blockingScore": 100,
            "sanctionsFloor": 0,
            "nonBlockingMax": 99,
            "sumOfContributions": 45,
            "total": 45,
        },
        "futureBreakdownField": "kept",
    },
}


def test_screen_address_parses_the_score_explanation() -> None:
    c = make_client(Recorder([httpx.Response(200, json=SAMPLE)]))
    res = c.screening.screen_address(ScreenAddressRequest(address=TEST_ADDRESS, chain="ethereum"))
    assert isinstance(res, ScreeningResponse)
    b = res.score_breakdown
    assert isinstance(b, ScoreBreakdown) and b.method == "INDICATOR_SUM"
    assert b.layers is not None and len(b.layers) == 2
    assert b.layers[0].capped_by == ["ADVERSE_CAP"]
    assert b.layers[0].reasons is not None and b.layers[0].reasons[0].params == {
        "category": "MIXER",
        "hops": 1,
    }
    assert (
        b.layers[1].status == "NOT_ANALYZED" and b.layers[1].status_reason == "CAPABILITY_MISSING"
    )
    assert b.arithmetic is not None and b.arithmetic.total == res.risk_score == 45
    assert res.breakdown_version == "1"
    assert res.not_analyzed is not None and isinstance(res.not_analyzed[0], NotAnalyzedItem)
    assert res.not_analyzed[1].capability is None
    assert res.threshold_outcome == "REVIEW"
    assert isinstance(res.thresholds, ThresholdsApplied) and res.thresholds.source == "DEFAULT"


def test_unknown_fields_are_kept_and_null_breakdown_is_accepted() -> None:
    res = ScreeningResponse.model_validate(SAMPLE)
    assert res.score_breakdown is not None
    assert (res.score_breakdown.model_extra or {})["futureBreakdownField"] == "kept"
    assert res.thresholds is not None and (res.thresholds.model_extra or {})["future"] == 1
    older = copy.deepcopy(SAMPLE)
    older.update(scoreBreakdown=None, breakdownVersion=None, thresholdOutcome=None, riskScore=None)
    del older["notAnalyzed"]
    res2 = ScreeningResponse.model_validate(older)
    assert res2.score_breakdown is None and res2.threshold_outcome is None
    assert res2.not_analyzed is None


def test_score_thresholds_are_read_only_calls() -> None:
    r = Recorder(
        [
            httpx.Response(
                200,
                json={
                    "reviewAt": 30,
                    "blockAt": 60,
                    "source": "TENANT",
                    "version": 3,
                    "updatedAt": None,
                    "updatedBy": None,
                    "defaults": {"reviewAt": 40, "blockAt": 70},
                },
            ),
            httpx.Response(
                200,
                json={
                    "items": [
                        {
                            "action": "SET",
                            "actor": "a",
                            "changedAt": "2026-12-01T00:00:00Z",
                            "version": 3,
                            "previous": {"source": "DEFAULT"},
                            "current": {"reviewAt": 30, "blockAt": 60, "source": "TENANT"},
                        }
                    ]
                },
            ),
        ]
    )
    c = make_client(r)
    t = c.settings.get_score_thresholds()
    assert isinstance(t, ScoreThresholdSettings) and (t.review_at, t.block_at) == (30, 60)
    assert r.requests[0].method == "GET" and r.requests[0].url.path.endswith(
        "/settings/score-thresholds"
    )
    page = c.settings.get_score_threshold_audit(limit=5)
    assert isinstance(page, ScoreThresholdAuditPage) and page.items[0].current is not None
    assert page.items[0].current.review_at == 30
    assert r.requests[1].url.path.endswith("/settings/score-thresholds/audit")
    assert r.requests[1].url.params["limit"] == "5"
    assert not hasattr(c.settings, "set_score_thresholds")
