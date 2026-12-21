"""Deterministic eligibility engine. No LLM is involved in any decision."""
from typing import Any

ELIGIBLE, NOT_ELIGIBLE, NEEDS_VERIFICATION = "eligible", "not_eligible", "needs_verification"

OPERATORS = {
    "eq": lambda a, b: str(a).strip().lower() == str(b).strip().lower(),
    "in": lambda a, b: str(a).strip().lower() in [str(x).strip().lower() for x in b],
    "gte": lambda a, b: a >= b,
    "lte": lambda a, b: a <= b,
    "between": lambda a, b: b[0] <= a <= b[1],
}


def check_rule(rule: dict, profile: dict[str, Any]) -> dict:
    value = profile.get(rule["field"])
    trusted = rule.get("verification") in ("verified", "demo")
    operator = OPERATORS.get(rule["operator"])
    if value in (None, "") or not trusted or operator is None:
        passed = None  # unknown: never guess
    else:
        passed = bool(operator(value, rule["value"]))
    return {
        "rule_id": rule["id"],
        "field": rule["field"],
        "condition": rule["condition"],
        "condition_te": rule.get("condition_te", rule["condition"]),
        "your_value": value,
        "passed": passed,
        "source_document": rule.get("source_document"),
        "source_page": rule.get("source_page"),
        "verification": rule.get("verification", "unverified"),
    }


def evaluate(scheme: dict, profile: dict[str, Any]) -> dict:
    checks = [check_rule(rule, profile) for rule in scheme.get("rules", [])]
    if any(c["passed"] is False for c in checks):
        status = NOT_ELIGIBLE
    elif not checks or any(c["passed"] is None for c in checks):
        status = NEEDS_VERIFICATION
    else:
        status = ELIGIBLE
    return {"scheme_id": scheme["id"], "status": status, "checks": checks}
