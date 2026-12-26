"""Small deterministic quality gate evaluator."""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from sopforge.domain.models import QualityCheckResult, QualityResult


def _read_path(target: Any, path: str) -> Any:
    value = target
    for part in path.split("."):
        if isinstance(value, Mapping):
            if part not in value:
                return None
            value = value[part]
        else:
            value = getattr(value, part, None)
        if value is None:
            return None
    return value


def _as_text(value: Any) -> str:
    return value if isinstance(value, str) else str(value)


def evaluate_quality_rules(
    target: Any, rules: Mapping[str, Any] | Sequence[Mapping[str, Any]]
) -> QualityResult:
    """Evaluate supported rules and return every individual check."""

    if isinstance(rules, Mapping):
        rule_items = list(rules.items())
    else:
        rule_items = []
        for rule in rules:
            if isinstance(rule, Mapping) and len(rule) == 1:
                rule_items.extend(rule.items())
            elif isinstance(rule, Mapping) and "rule" in rule:
                rule_items.append((rule["rule"], rule.get("value", rule.get("expected"))))
    checks: list[QualityCheckResult] = []

    def add(
        rule: str, passed: bool, message: str, actual: Any = None, expected: Any = None
    ) -> None:
        checks.append(
            QualityCheckResult(
                rule=rule, passed=passed, message=message, actual=actual, expected=expected
            )
        )

    for rule, expected in rule_items:
        if rule == "required_fields":
            fields = expected or []
            missing = [field for field in fields if _read_path(target, str(field)) is None]
            add(
                rule,
                not missing,
                "All required fields are present" if not missing else f"Missing fields: {missing}",
                missing,
                fields,
            )
        elif rule in {"min_length", "max_length"}:
            if isinstance(expected, Mapping):
                for field, limit in expected.items():
                    actual_value = _read_path(target, str(field))
                    actual = len(actual_value) if actual_value is not None else 0
                    passed = actual >= limit if rule == "min_length" else actual <= limit
                    add(f"{rule}.{field}", passed, f"{field} length is {actual}", actual, limit)
            else:
                actual = len(target) if hasattr(target, "__len__") else 0
                passed = actual >= expected if rule == "min_length" else actual <= expected
                add(rule, passed, f"Length is {actual}", actual, expected)
        elif rule == "forbidden_phrases":
            text = _as_text(target).lower()
            found = [phrase for phrase in (expected or []) if str(phrase).lower() in text]
            add(
                rule,
                not found,
                "No forbidden phrase found" if not found else f"Found forbidden phrases: {found}",
                found,
                expected,
            )
        elif rule == "required_keywords":
            text = _as_text(target).lower()
            missing = [word for word in (expected or []) if str(word).lower() not in text]
            add(
                rule,
                not missing,
                "All keywords are present" if not missing else f"Missing keywords: {missing}",
                missing,
                expected,
            )
        elif rule == "min_list_items":
            if isinstance(expected, Mapping):
                for field, limit in expected.items():
                    actual_value = _read_path(target, str(field)) or []
                    actual = (
                        len(actual_value)
                        if isinstance(actual_value, Sequence) and not isinstance(actual_value, str)
                        else 0
                    )
                    add(
                        f"{rule}.{field}",
                        actual >= limit,
                        f"{field} has {actual} items",
                        actual,
                        limit,
                    )
            else:
                actual = (
                    len(target)
                    if isinstance(target, Sequence) and not isinstance(target, str)
                    else 0
                )
                add(rule, actual >= expected, f"List has {actual} items", actual, expected)
        elif rule == "min_score":
            actual = _read_path(target, "score")
            if actual is None and isinstance(target, (int, float)):
                actual = target
            add(
                rule,
                actual is not None and actual >= expected,
                f"Score is {actual}",
                actual,
                expected,
            )
        else:
            add(str(rule), False, f"Unsupported quality rule '{rule}'", None, expected)

    passed_count = sum(check.passed for check in checks)
    score = passed_count / len(checks) if checks else 1.0
    failures = [check.message for check in checks if not check.passed]
    return QualityResult(passed=not failures, score=score, checks=checks, failures=failures)
