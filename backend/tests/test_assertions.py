"""Unit tests for assertion evaluation."""

from engine.assertions import evaluate_assertions

CONTEXT = {
    "status_code": 200,
    "headers": {"content-type": "application/json", "x-test": "yes"},
    "body": '{"status": "ok", "items": [1, 2]}',
    "json": {"status": "ok", "items": [1, 2]},
    "latency_ms": 42,
}


def _evaluate(assertion):
    results, fatal = evaluate_assertions([assertion], CONTEXT)
    return results[0], fatal


def test_status_code_range():
    result, fatal = _evaluate({"source": "status_code", "operator": "in", "expected": ["200-299"]})
    assert result["passed"] is True
    assert fatal == []


def test_body_contains_and_not_contains():
    passed, _ = _evaluate({"source": "body", "operator": "contains", "expected": '"status"'})
    assert passed["passed"] is True

    failed, fatal = _evaluate({"source": "body", "operator": "not_contains", "expected": "ok"})
    assert failed["passed"] is False
    assert fatal


def test_json_path_and_expression_source():
    result, _ = _evaluate({"source": "json_path($.status)", "operator": "equals", "expected": "ok"})
    assert result["passed"] is True

    result, _ = _evaluate(
        {"source": "json_path", "expr": "$.items[1]", "operator": "equals", "expected": 2}
    )
    assert result["passed"] is True


def test_header_source():
    result, _ = _evaluate({"source": "header(X-Test)", "operator": "equals", "expected": "yes"})
    assert result["passed"] is True


def test_numeric_comparison_and_regex():
    assert _evaluate({"source": "latency_ms", "operator": "lt", "expected": 100})[0]["passed"]
    assert _evaluate({"source": "body", "operator": "regex", "expected": r'"status":\s*"ok"'})[0][
        "passed"
    ]


def test_invalid_regex_fails_instead_of_raising():
    result, fatal = _evaluate({"source": "body", "operator": "regex", "expected": "("})
    assert result["passed"] is False
    assert fatal


def test_observe_severity_does_not_fail_the_probe():
    result, fatal = (
        evaluate_assertions(
            [{"source": "latency_ms", "operator": "lt", "expected": 10, "severity": "observe"}],
            CONTEXT,
        )[0],
        evaluate_assertions(
            [{"source": "latency_ms", "operator": "lt", "expected": 10, "severity": "observe"}],
            CONTEXT,
        )[1],
    )
    assert result[0]["passed"] is False
    assert fatal == []


def test_is_json_and_schema():
    assert _evaluate({"source": "body", "operator": "is_json"})[0]["passed"] is True
    schema = {"type": "object", "required": ["status"]}
    assert _evaluate({"source": "json", "operator": "json_schema", "expected": schema})[0]["passed"]
