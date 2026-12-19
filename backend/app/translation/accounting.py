"""Shared API call accounting, thinking-token tracking, and standard-price cost reporting."""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

from .config import load_pricing_config


class ApiCallBudgetExceeded(RuntimeError):
    """Raised before launching an API request that would exceed --max-api-calls."""


@dataclass
class ApiCallRecord:
    call_number: int
    timestamp: str
    model_id: str
    purpose: str  # "translate", "missing_languages", "retry", "backtranslation", "comparison"
    scheme_id: str
    languages: list[str]
    retry_index: int
    estimated_input_tokens: int
    estimated_output_tokens: int
    measured_input_tokens: int | None = None
    measured_output_tokens: int | None = None
    measured_thinking_tokens: int | str = "unavailable"
    raw_usage_metadata: dict[str, Any] = field(default_factory=dict)
    batch_role: str = "single"  # "single" | "parent" | "child"
    parent_call_number: int | None = None
    status: str = "ok"  # "ok" | "error"
    http_status: int | str | None = None
    error_type: str | None = None
    error_message: str | None = None
    duration_seconds: float | None = None
    retried: bool = False
    split_triggered: bool = False
    saved_output: bool = False


def extract_usage_tokens(usage_metadata: dict[str, Any] | None) -> tuple[int | None, int | None, int | str]:
    """Extract (input_tokens, output_tokens, thinking_tokens_or_'unavailable') cleanly."""
    if not isinstance(usage_metadata, dict) or not usage_metadata:
        return None, None, "unavailable"

    inp = usage_metadata.get("input_tokens")
    if inp is None:
        inp = usage_metadata.get("prompt_token_count")

    out = usage_metadata.get("output_tokens")
    if out is None:
        out = usage_metadata.get("candidates_token_count")

    # Thinking tokens may be nested in output_token_details or top-level SDK fields
    thinking: int | str = "unavailable"
    details = usage_metadata.get("output_token_details")
    if isinstance(details, dict):
        for detail_key in ("reasoning", "thoughts", "thinking"):
            if detail_key in details and details[detail_key] is not None:
                thinking = int(details[detail_key])
                break
    if thinking == "unavailable":
        for top_key in ("thoughts_token_count", "reasoning_tokens", "thinking_tokens"):
            if top_key in usage_metadata and usage_metadata[top_key] is not None:
                thinking = int(usage_metadata[top_key])
                break

    return (
        int(inp) if inp is not None else None,
        int(out) if out is not None else None,
        thinking,
    )


class ApiCallLedger:
    """Thread-unsafe single-run counter enforcing --max-api-calls across all purposes."""

    def __init__(self, max_api_calls: int | None = None) -> None:
        self.max_api_calls = max_api_calls
        self.records: list[ApiCallRecord] = []

    @property
    def calls_used(self) -> int:
        return len(self.records)

    def ensure_budget(self, purpose: str, scheme_id: str) -> None:
        if self.max_api_calls is not None and self.calls_used >= self.max_api_calls:
            raise ApiCallBudgetExceeded(
                f"API call cap ({self.max_api_calls}) reached before {purpose} for scheme {scheme_id}"
            )

    def reserve_call(
        self,
        *,
        model_id: str,
        purpose: str,
        scheme_id: str,
        languages: list[str],
        retry_index: int,
        estimated_input_tokens: int,
        estimated_output_tokens: int,
        batch_role: str = "single",
        parent_call_number: int | None = None,
        retried: bool = False,
    ) -> ApiCallRecord:
        self.ensure_budget(purpose, scheme_id)
        rec = ApiCallRecord(
            call_number=self.calls_used + 1,
            timestamp=datetime.now(timezone.utc).isoformat(),
            model_id=model_id,
            purpose=purpose,
            scheme_id=scheme_id,
            languages=list(languages),
            retry_index=retry_index,
            estimated_input_tokens=estimated_input_tokens,
            estimated_output_tokens=estimated_output_tokens,
            batch_role=batch_role,
            parent_call_number=parent_call_number,
            retried=retried,
        )
        self.records.append(rec)
        return rec

    def record_measurement(self, rec: ApiCallRecord, usage_metadata: dict[str, Any] | None) -> None:
        inp, out, thinking = extract_usage_tokens(usage_metadata)
        rec.measured_input_tokens = inp
        rec.measured_output_tokens = out
        rec.measured_thinking_tokens = thinking
        if isinstance(usage_metadata, dict):
            rec.raw_usage_metadata = dict(usage_metadata)

    def record_outcome(
        self,
        rec: ApiCallRecord,
        *,
        status: str,
        duration_seconds: float | None = None,
        http_status: int | str | None = None,
        error_type: str | None = None,
        error_message: str | None = None,
        split_triggered: bool | None = None,
        retried: bool | None = None,
        saved_output: bool | None = None,
    ) -> None:
        rec.status = status
        if duration_seconds is not None:
            rec.duration_seconds = round(float(duration_seconds), 3)
        if http_status is not None:
            rec.http_status = http_status
        if error_type is not None:
            rec.error_type = error_type
        if error_message is not None:
            rec.error_message = error_message
        if split_triggered is not None:
            rec.split_triggered = split_triggered
        if retried is not None:
            rec.retried = retried
        if saved_output is not None:
            rec.saved_output = saved_output


def compute_cost_report(
    ledger: ApiCallLedger,
    *,
    dry_run_estimates: list[dict[str, Any]] | None = None,
    config_path: str | None = None,
) -> dict[str, Any]:
    """Compute input, output, and total costs using STANDARD pricing, keeping measured vs estimated separate."""
    cfg = load_pricing_config(config_path)
    models_cfg = cfg["models"]

    by_model: dict[str, dict[str, Any]] = {}

    def _bucket(model_id: str) -> dict[str, Any]:
        if model_id not in by_model:
            meta = models_cfg.get(model_id)
            by_model[model_id] = {
                "model_id": model_id,
                "calls": 0,
                "estimated_input_tokens": 0,
                "estimated_output_tokens": 0,
                "measured_input_tokens": 0,
                "measured_output_tokens": 0,
                "measured_thinking_tokens": "unavailable",
                "thinking_tokens_numeric_calls": 0,
                "thinking_tokens_unavailable_calls": 0,
                "failed_calls_with_unavailable_usage": 0,
                "pricing_verified": bool(meta and meta.get("price_verified")),
                "pricing_status": meta["status"] if meta else "unverified_model",
                "standard_input_per_1m_usd": meta.get("standard_input_per_1m_usd") if meta else "unverified",
                "standard_output_per_1m_usd": meta.get("standard_output_per_1m_usd") if meta else "unverified",
                "intro_input_per_1m_usd": meta.get("intro_input_per_1m_usd") if meta else None,
                "intro_output_per_1m_usd": meta.get("intro_output_per_1m_usd") if meta else None,
                "thinking_billed_as_output": meta.get("thinking_billed_as_output", True) if meta else True,
            }
        return by_model[model_id]

    for rec in ledger.records:
        b = _bucket(rec.model_id)
        b["calls"] += 1
        b["estimated_input_tokens"] += rec.estimated_input_tokens
        b["estimated_output_tokens"] += rec.estimated_output_tokens
        if rec.measured_input_tokens is not None:
            b["measured_input_tokens"] += rec.measured_input_tokens
        if rec.measured_output_tokens is not None:
            b["measured_output_tokens"] += rec.measured_output_tokens
        if rec.status == "error" and rec.measured_input_tokens is None and rec.measured_output_tokens is None:
            b["failed_calls_with_unavailable_usage"] += 1
        if isinstance(rec.measured_thinking_tokens, int):
            prev = b["measured_thinking_tokens"]
            b["measured_thinking_tokens"] = (prev if isinstance(prev, int) else 0) + rec.measured_thinking_tokens
            b["thinking_tokens_numeric_calls"] += 1
        else:
            b["thinking_tokens_unavailable_calls"] += 1

    for est_item in dry_run_estimates or []:
        b = _bucket(est_item["model_id"])
        b["estimated_input_tokens"] += int(est_item.get("estimated_input_tokens", 0))
        b["estimated_output_tokens"] += int(est_item.get("estimated_output_tokens", 0))

    total_est_cost_usd: float | str = 0.0
    total_meas_cost_usd: float | str = 0.0
    model_reports: list[dict[str, Any]] = []

    for model_id, b in by_model.items():
        in_rate = b["standard_input_per_1m_usd"]
        out_rate = b["standard_output_per_1m_usd"]
        if not b["pricing_verified"] or not isinstance(in_rate, (int, float)) or not isinstance(out_rate, (int, float)):
            est_in_cost: float | str = "unverified"
            est_out_cost: float | str = "unverified"
            est_total: float | str = "unverified"
            meas_in_cost: float | str = "unverified"
            meas_out_cost: float | str = "unverified"
            meas_total: float | str = "unverified"
            total_est_cost_usd = "unverified"
            total_meas_cost_usd = "unverified"
        else:
            est_in_cost = round((b["estimated_input_tokens"] / 1_000_000.0) * in_rate, 6)
            est_out_cost = round((b["estimated_output_tokens"] / 1_000_000.0) * out_rate, 6)
            est_total = round(est_in_cost + est_out_cost, 6)

            meas_in_cost = round((b["measured_input_tokens"] / 1_000_000.0) * in_rate, 6)
            # Note: Gemini API output_tokens already includes thinking tokens when billed as output;
            # we track thinking_tokens separately for transparency without double-charging.
            meas_out_cost = round((b["measured_output_tokens"] / 1_000_000.0) * out_rate, 6)
            meas_total = round(meas_in_cost + meas_out_cost, 6)

            if isinstance(total_est_cost_usd, float):
                total_est_cost_usd = round(total_est_cost_usd + est_total, 6)
            if isinstance(total_meas_cost_usd, float):
                total_meas_cost_usd = round(total_meas_cost_usd + meas_total, 6)

        intro_in = b.get("intro_input_per_1m_usd")
        intro_out = b.get("intro_output_per_1m_usd")
        intro_block: dict[str, Any] | None = None
        if b["pricing_verified"] and isinstance(intro_in, (int, float)) and isinstance(intro_out, (int, float)):
            i_est_in = round((b["estimated_input_tokens"] / 1_000_000.0) * intro_in, 6)
            i_est_out = round((b["estimated_output_tokens"] / 1_000_000.0) * intro_out, 6)
            i_meas_in = round((b["measured_input_tokens"] / 1_000_000.0) * intro_in, 6)
            i_meas_out = round((b["measured_output_tokens"] / 1_000_000.0) * intro_out, 6)
            intro_block = {
                "label": "introductory_pricing",
                "official_end_date": "2026-12-31",
                "estimated_cost_usd": {
                    "input": i_est_in,
                    "output": i_est_out,
                    "total": round(i_est_in + i_est_out, 6),
                },
                "measured_cost_usd": {
                    "input": i_meas_in,
                    "output": i_meas_out,
                    "total": round(i_meas_in + i_meas_out, 6),
                },
            }

        model_reports.append({
            **b,
            "estimated_cost_usd": {
                "input": est_in_cost,
                "output": est_out_cost,
                "total": est_total,
            },
            "measured_cost_usd": {
                "input": meas_in_cost,
                "output": meas_out_cost,
                "total": meas_total,
            },
            "introductory_pricing": intro_block,
        })

    return {
        "pricing_source_url": cfg["pricing_source_url"],
        "date_checked": cfg["date_checked"],
        "pricing_basis": "standard",
        "models_table_used": {
            k: {
                "status": v["status"],
                "standard_input_per_1m_usd": v["standard_input_per_1m_usd"],
                "standard_output_per_1m_usd": v["standard_output_per_1m_usd"],
                "output_token_limit": v["output_token_limit"],
                "lowest_thinking_level": v.get("lowest_thinking_level"),
                "price_verified": v.get("price_verified", False),
            }
            for k, v in models_cfg.items()
        },
        "total_calls": ledger.calls_used,
        "by_model": model_reports,
        "total_estimated_cost_usd": total_est_cost_usd,
        "total_measured_cost_usd": total_meas_cost_usd,
        "calls": [
            {
                "call_number": r.call_number,
                "timestamp": r.timestamp,
                "model_id": r.model_id,
                "purpose": r.purpose,
                "scheme_id": r.scheme_id,
                "languages": r.languages,
                "retry_index": r.retry_index,
                "estimated_input_tokens": r.estimated_input_tokens,
                "estimated_output_tokens": r.estimated_output_tokens,
                "measured_input_tokens": r.measured_input_tokens,
                "measured_output_tokens": r.measured_output_tokens,
                "measured_thinking_tokens": r.measured_thinking_tokens,
                "raw_usage_metadata": r.raw_usage_metadata,
                "batch_role": r.batch_role,
                "parent_call_number": r.parent_call_number,
                "status": r.status,
                "http_status": r.http_status,
                "error_type": r.error_type,
                "error_message": r.error_message,
                "duration_seconds": r.duration_seconds,
                "retried": r.retried,
                "split_triggered": r.split_triggered,
                "saved_output": r.saved_output,
            }
            for r in ledger.records
        ],
    }
