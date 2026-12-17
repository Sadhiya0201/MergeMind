from backend.app.review.review_engine import MergeMindReviewEngine


def make_engine():
    return MergeMindReviewEngine.__new__(MergeMindReviewEngine)


def make_memories():
    return [
        {
            "id": "memory-decimal-001",
            "text": "The team requires Decimal for monetary calculations.",
        },
        {
            "id": "memory-validation-002",
            "text": "The team requires input validation for public API functions.",
        },
    ]


def test_valid_memory_evidence_is_accepted():
    engine = make_engine()
    findings = [{
        "title": "Money precision",
        "basis": "team_precedent",
        "evidence_ids": ["memory-decimal-001"],
    }]

    result = engine.verify_evidence(findings, make_memories())

    assert result[0]["basis"] == "team_precedent"
    assert result[0]["evidence_ids"] == ["memory-decimal-001"]
    assert len(result[0]["historical_evidence"]) == 1


def test_fabricated_memory_evidence_is_rejected():
    engine = make_engine()
    findings = [{
        "title": "Fabricated evidence",
        "basis": "team_precedent",
        "evidence_ids": ["fake-memory-999"],
    }]

    result = engine.verify_evidence(findings, make_memories())

    assert result[0]["basis"] == "general_best_practice"
    assert result[0]["evidence_ids"] == []
    assert result[0]["historical_evidence"] == []


def test_mixed_evidence_keeps_only_valid_ids():
    engine = make_engine()
    findings = [{
        "title": "Mixed evidence",
        "basis": "team_precedent",
        "evidence_ids": [
            "memory-validation-002",
            "fake-memory-999",
        ],
    }]

    result = engine.verify_evidence(findings, make_memories())

    assert result[0]["basis"] == "team_precedent"
    assert result[0]["evidence_ids"] == ["memory-validation-002"]
    assert len(result[0]["historical_evidence"]) == 1


def test_general_best_practice_has_no_historical_evidence():
    engine = make_engine()
    findings = [{
        "title": "General best practice",
        "basis": "general_best_practice",
        "evidence_ids": [],
    }]

    result = engine.verify_evidence(findings, make_memories())

    assert result[0]["basis"] == "general_best_practice"
    assert result[0]["evidence_ids"] == []
    assert result[0]["historical_evidence"] == []
