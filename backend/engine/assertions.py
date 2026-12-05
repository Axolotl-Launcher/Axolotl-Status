"""Pure assertion evaluation shared by all probe executors."""

import json
import re

import jsonschema
from jsonpath_ng import parse as parse_jsonpath


def evaluate_assertions(assertions: list[dict], context: dict) -> tuple[list[dict], list[dict]]:
    """Return serializable assertion results and the fatal failures."""
    results: list[dict] = []
    for item in assertions or []:
        severity = item.get("severity", "fatal")
        try:
            passed, actual = _evaluate_one(item, context)
        except Exception as exc:
            passed, actual = False, f"assertion error: {exc}"
        results.append(
            {
                "source": item.get("source"),
                "operator": item.get("operator"),
                "expected": _json_safe(item.get("expected")),
                "actual": _json_safe(actual),
                "passed": passed,
                "severity": severity,
            }
        )
    fatal_failures = [
        result for result in results if not result["passed"] and result["severity"] == "fatal"
    ]
    return results, fatal_failures


def _evaluate_one(item: dict, context: dict) -> tuple[bool, object]:
    actual = _resolve(item, context)
    passed = _apply(item.get("operator", "equals"), actual, item.get("expected"))
    return passed, actual


def _resolve(item: dict, context: dict):
    source = str(item.get("source", ""))
    if source.startswith("header(") and source.endswith(")"):
        name = source[len("header(") : -1].strip().lower()
        return context.get("headers", {}).get(name)
    if source.startswith("json_path(") and source.endswith(")"):
        return _json_path(context, source[len("json_path(") : -1])
    if source in {"json_path", "jsonPath"}:
        return _json_path(context, item.get("expr"))
    return context.get(source)


def _json_path(context: dict, expr) -> object:
    if not expr:
        return None
    matches = parse_jsonpath(str(expr)).find(context.get("json"))
    if not matches:
        return None
    return matches[0].value


def _apply(operator: str, actual, expected) -> bool:
    if operator == "exists":
        desired = True if expected is None else bool(expected)
        return (actual is not None) == desired
    if actual is None:
        return False

    if operator == "equals":
        return _loose_equal(actual, expected)
    if operator == "not_equals":
        return not _loose_equal(actual, expected)
    if operator == "contains":
        return str(expected) in str(actual)
    if operator == "not_contains":
        return str(expected) not in str(actual)
    if operator == "regex":
        return re.search(str(expected), str(actual)) is not None
    if operator in {"gt", "gte", "lt", "lte"}:
        return _numeric_compare(operator, actual, expected)
    if operator == "in":
        if not isinstance(expected, list | tuple):
            return False
        return any(_matches_entry(actual, entry) for entry in expected)
    if operator == "not_in":
        if not isinstance(expected, list | tuple):
            return False
        return not any(_matches_entry(actual, entry) for entry in expected)
    if operator == "is_json":
        try:
            json.loads(actual if isinstance(actual, str) else json.dumps(actual))
        except (TypeError, ValueError):
            return False
        return True
    if operator == "json_schema":
        instance = json.loads(actual) if isinstance(actual, str) else actual
        try:
            jsonschema.validate(instance=instance, schema=expected)
        except jsonschema.ValidationError:
            return False
        return True
    return False


def _loose_equal(actual, expected) -> bool:
    if actual == expected:
        return True
    return str(actual) == str(expected)


def _matches_entry(value, entry) -> bool:
    if isinstance(entry, str) and "-" in entry:
        low, _, high = entry.partition("-")
        if low.strip().isdigit() and high.strip().isdigit():
            try:
                return int(low) <= int(value) <= int(high)
            except (TypeError, ValueError):
                return False
    return _loose_equal(value, entry)


def _numeric_compare(operator: str, actual, expected) -> bool:
    try:
        left = float(actual)
        right = float(expected)
    except (TypeError, ValueError):
        return False
    if operator == "gt":
        return left > right
    if operator == "gte":
        return left >= right
    if operator == "lt":
        return left < right
    return left <= right


def _json_safe(value, limit: int = 1000):
    if value is None or isinstance(value, bool | int | float):
        return value
    if isinstance(value, str):
        return value[:limit]
    try:
        encoded = json.dumps(value, default=str)
    except (TypeError, ValueError):
        return repr(value)[:limit]
    if len(encoded) <= limit:
        return value
    return encoded[:limit]
