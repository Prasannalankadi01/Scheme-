"""Stage A scheme translation runner, Gemini client wrapper, and missing-key retries."""
from __future__ import annotations

import json
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Protocol

from ..core.config import settings
from .accounting import ApiCallBudgetExceeded, ApiCallLedger, compute_cost_report
from .batching import (
    compute_effective_safe_budget,
    estimate_language_output_tokens,
    plan_language_batches,
)
from .config import (
    DEFAULT_TRANSLATIONS_DIR,
    LANGUAGE_NAMES,
    TARGET_LANGUAGES,
    load_pricing_config,
)
from .hashing import (
    compute_source_hash,
    extract_translatable_source,
    extract_unique_prompt_payload,
    restore_full_translated_fields,
)
from .overlay import (
    compute_coverage_report,
    load_language_overlay,
    overlay_path,
    save_language_overlay,
)
from .validator import compare_backtranslation, validate_scheme_translation

log = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEMO_DATASET_PATH = REPO_ROOT / "data" / "rules" / "demo_schemes.json"
MASTER_DATASET_PATH = REPO_ROOT / "data" / "schemes" / "processed" / "master_schemes.json"


@dataclass
class ClientCallResponse:
    text: str
    usage_metadata: dict[str, Any] | None = None


class TranslationClient(Protocol):
    def generate_json(
        self,
        *,
        model_id: str,
        prompt: str,
        lowest_thinking_level: str | None,
    ) -> ClientCallResponse:
        ...


class GeminiTranslationClient:
    """Live LangChain Gemini wrapper (never invoked in Stage A, tests, or dry runs)."""

    def __init__(self, api_key: str | None = None, timeout: int = 45) -> None:
        self._api_key = api_key if api_key is not None else settings.google_api_key
        self._timeout = timeout

    def generate_json(
        self,
        *,
        model_id: str,
        prompt: str,
        lowest_thinking_level: str | None,
    ) -> ClientCallResponse:
        if not self._api_key:
            raise RuntimeError("GOOGLE_API_KEY is not configured")

        from langchain_google_genai import ChatGoogleGenerativeAI

        kwargs: dict[str, Any] = {
            "model": model_id,
            "google_api_key": self._api_key,
            "max_retries": 0,  # retries are explicitly accounted for in ApiCallLedger
            "timeout": self._timeout,
            "response_mime_type": "application/json",
        }
        if lowest_thinking_level:
            kwargs["thinking_level"] = lowest_thinking_level
        else:
            kwargs["temperature"] = 0.1

        llm = ChatGoogleGenerativeAI(**kwargs)
        msg = llm.invoke(prompt)
        content = msg.content
        if isinstance(content, list):
            content = "".join(
                block.get("text", "") if isinstance(block, dict) else str(block)
                for block in content
            )
        usage = getattr(msg, "usage_metadata", None)
        if not isinstance(usage, dict):
            resp_meta = getattr(msg, "response_metadata", None) or {}
            usage = resp_meta.get("usage_metadata") if isinstance(resp_meta, dict) else None
        return ClientCallResponse(text=str(content), usage_metadata=usage)


def resolve_model_settings(model_id: str | None, config_path: str | None = None) -> tuple[str, str | None, str]:
    """Resolve model ID, lowest supported thinking level, and status without silent deprecation substitution."""
    chosen = (model_id or settings.gemini_model or "gemini-3.1-flash-lite").strip()
    cfg = load_pricing_config(config_path)
    meta = cfg["models"].get(chosen)
    if not meta:
        return chosen, None, "unverified_model"
    return chosen, meta.get("lowest_thinking_level"), str(meta.get("status", "active"))


def _parse_json_object(raw: str) -> dict[str, Any] | None:
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*|\s*```$", "", cleaned, flags=re.DOTALL).strip()
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, dict) else None
    except json.JSONDecodeError:
        match = re.search(r"\{.*\}", cleaned, flags=re.DOTALL)
        if not match:
            return None
        try:
            parsed = json.loads(match.group(0))
            return parsed if isinstance(parsed, dict) else None
        except json.JSONDecodeError:
            return None


def build_translation_prompt(
    scheme_id: str,
    source_payload: dict[str, Any],
    target_langs: list[str],
    field_subset: list[str] | None = None,
) -> str:
    payload = (
        {k: source_payload[k] for k in field_subset if k in source_payload}
        if field_subset
        else source_payload
    )
    lang_spec = ", ".join(f"{code} ({LANGUAGE_NAMES[code]})" for code in target_langs)
    return (
        f"You are translating Indian government scheme record {scheme_id!r} into these target languages: "
        f"{lang_spec}.\n"
        "STRICT RULES:\n"
        "1. Preserve ALL numbers, currency amounts (with Western digits 0-9 and ₹/Rs.), dates, years, "
        "URLs, domains, phone/helpline numbers, scheme IDs, and official abbreviations (PM-KISAN, AICTE, "
        "PMFBY, AB-PMJAY, OBC, SC, ST, EBC, DNT, BPL, MSME, UDID) accurately.\n"
        "2. For 'name', keep the official English name/acronym recognizable alongside the native translation.\n"
        "3. Preserve negation, exclusions, and eligibility thresholds without altering meaning.\n"
        "4. Preserve exact 'documents' keys and exact 'steps' array length and order.\n"
        "5. Return ONLY a valid JSON object keyed by exact language code: "
        f"{json.dumps(target_langs)}. Each language value must mirror the source object keys.\n\n"
        f"ENGLISH SOURCE:\n{json.dumps(payload, ensure_ascii=False, indent=2)}"
    )


def build_backtranslation_prompt(lang: str, translated_subset: dict[str, str]) -> str:
    return (
        f"Translate the following {LANGUAGE_NAMES.get(lang, lang)} government scheme fields back into "
        "faithful English literally (keeping all numbers, amounts, thresholds, and negations exact). "
        "Return ONLY a JSON object with the exact same keys.\n\n"
        f"{json.dumps(translated_subset, ensure_ascii=False, indent=2)}"
    )


def load_dataset_records(
    dataset: str = "demo",
    scheme_ids: list[str] | None = None,
    limit: int | None = None,
) -> list[dict[str, Any]]:
    if dataset == "demo":
        records = json.loads(DEMO_DATASET_PATH.read_text(encoding="utf-8"))
    elif dataset in ("master", "priority"):
        records = json.loads(MASTER_DATASET_PATH.read_text(encoding="utf-8"))
    else:
        raise ValueError(f"Unsupported dataset: {dataset}")

    if scheme_ids:
        wanted = set(scheme_ids)
        records = [r for r in records if r.get("id") in wanted]
    if limit is not None:
        records = records[:limit]
    return records


def _langs_needing_translation(
    scheme: dict[str, Any],
    requested_langs: tuple[str, ...] | list[str],
    overlays: dict[str, dict[str, Any]],
) -> list[str]:
    sid = str(scheme["id"])
    cur_hash = compute_source_hash(scheme)
    needed: list[str] = []
    for lang in requested_langs:
        entry = overlays[lang]["schemes"].get(sid)
        if not isinstance(entry, dict):
            needed.append(lang)
            continue

        approved = entry.get("approved_fields")
        candidate = entry.get("pending_candidate")
        if isinstance(approved, dict) and approved.get("approved_source_hash") == cur_hash:
            # Never regenerate verified/seeded translations when English hash still matches
            continue
        if (
            isinstance(candidate, dict)
            and candidate.get("source_hash") == cur_hash
            and candidate.get("validation_status") == "translated"
        ):
            continue
        needed.append(lang)
    return needed


@dataclass
class RunResult:
    dry_run: bool
    model_id: str
    model_status: str
    schemes_considered: int
    schemes_processed: int
    schemes_skipped: int
    stopped_due_to_budget: bool
    budget_message: str | None
    coverage_report: dict[str, Any]
    cost_report: dict[str, Any]
    planned_batches: list[dict[str, Any]] = field(default_factory=list)


def run_translation_pipeline(
    *,
    schemes: list[dict[str, Any]],
    languages: tuple[str, ...] | list[str] = TARGET_LANGUAGES,
    overlay_dir: Path = DEFAULT_TRANSLATIONS_DIR,
    model_id: str | None = None,
    max_api_calls: int | None = None,
    dry_run: bool = False,
    verify_backtranslation: bool = False,
    client: TranslationClient | None = None,
    max_api_retries: int = 2,
    max_missing_retries: int = 2,
    config_path: str | None = None,
) -> RunResult:
    """Execute or dry-run scheme translations cleanly while respecting budgets and approved snapshots."""
    chosen_model, lowest_thinking, model_status = resolve_model_settings(model_id, config_path)
    if model_status.startswith("deprecated"):
        log.warning("Selected model %s has status %s", chosen_model, model_status)

    overlays = {lang: load_language_overlay(overlay_dir, lang) for lang in languages}
    ledger = ApiCallLedger(max_api_calls=max_api_calls)
    dry_estimates: list[dict[str, Any]] = []
    planned_batches: list[dict[str, Any]] = []

    processed_schemes = 0
    skipped_schemes = 0
    stopped_budget = False
    budget_msg: str | None = None

    if dry_run:
        for scheme in schemes:
            needed = _langs_needing_translation(scheme, languages, overlays)
            if not needed:
                skipped_schemes += 1
                continue
            processed_schemes += 1
            plan = plan_language_batches(scheme, needed, chosen_model, config_path)
            planned_batches.append({
                "scheme_id": plan.scheme_id,
                "needed_languages": needed,
                "batches": plan.batches,
                "estimated_input_tokens_per_call": plan.estimated_input_tokens_per_call,
                "batch_estimated_output_tokens": plan.batch_estimated_output_tokens,
                "effective_safe_budget": plan.effective_safe_budget,
                "split_by_field_required": plan.split_by_field_required,
            })
            for idx, batch_langs in enumerate(plan.batches):
                # Count field-group splits if a single language overflows budget
                field_groups = plan.split_by_field_required.get(batch_langs[0]) if len(batch_langs) == 1 else None
                calls_for_batch = len(field_groups) if field_groups else 1
                for _ in range(calls_for_batch):
                    dry_estimates.append({
                        "model_id": chosen_model,
                        "estimated_input_tokens": plan.estimated_input_tokens_per_call,
                        "estimated_output_tokens": max(
                            1,
                            plan.batch_estimated_output_tokens[idx] // calls_for_batch,
                        ),
                    })
        cost_rep = compute_cost_report(ledger, dry_run_estimates=dry_estimates, config_path=config_path)
        cov_rep = compute_coverage_report(schemes, overlay_dir, tuple(languages))
        return RunResult(
            dry_run=True,
            model_id=chosen_model,
            model_status=model_status,
            schemes_considered=len(schemes),
            schemes_processed=processed_schemes,
            schemes_skipped=skipped_schemes,
            stopped_due_to_budget=False,
            budget_message=None,
            coverage_report=cov_rep,
            cost_report=cost_rep,
            planned_batches=planned_batches,
        )

    active_client = client or GeminiTranslationClient()

    def _invoke_with_accounting(
        *,
        purpose: str,
        scheme_id: str,
        batch_langs: list[str],
        prompt: str,
        est_in: int,
        est_out: int,
    ) -> dict[str, Any] | None:
        last_parsed: dict[str, Any] | None = None
        for retry_idx in range(max_api_retries + 1):
            rec = ledger.reserve_call(
                model_id=chosen_model,
                purpose="retry" if retry_idx > 0 else purpose,
                scheme_id=scheme_id,
                languages=batch_langs,
                retry_index=retry_idx,
                estimated_input_tokens=est_in,
                estimated_output_tokens=est_out,
            )
            try:
                resp = active_client.generate_json(
                    model_id=chosen_model,
                    prompt=prompt,
                    lowest_thinking_level=lowest_thinking,
                )
                ledger.record_measurement(rec, resp.usage_metadata)
                parsed = _parse_json_object(resp.text)
                if parsed is not None:
                    last_parsed = parsed
                    break
            except ApiCallBudgetExceeded:
                raise
            except Exception as exc:
                log.warning("Translation call failed (%s retry=%d): %s", scheme_id, retry_idx, type(exc).__name__)
        return last_parsed

    try:
        for scheme in schemes:
            sid = str(scheme["id"])
            needed = _langs_needing_translation(scheme, languages, overlays)
            if not needed:
                skipped_schemes += 1
                continue

            processed_schemes += 1
            cur_hash = compute_source_hash(scheme)
            prompt_payload, aliases = extract_unique_prompt_payload(scheme)
            english_src = extract_translatable_source(scheme)
            plan = plan_language_batches(scheme, needed, chosen_model, config_path)
            raw_by_lang: dict[str, dict[str, Any]] = {}
            call_usage_by_lang: dict[str, dict[str, Any]] = {}

            for b_idx, batch_langs in enumerate(plan.batches):
                if len(batch_langs) == 1 and batch_langs[0] in plan.split_by_field_required:
                    # Single-language overflow: split by field group and reassemble
                    only_lang = batch_langs[0]
                    assembled: dict[str, Any] = {}
                    groups = plan.split_by_field_required[only_lang]
                    for fgroup in groups:
                        f_prompt = build_translation_prompt(sid, prompt_payload, [only_lang], field_subset=fgroup)
                        parsed_part = _invoke_with_accounting(
                            purpose="translate_field_group",
                            scheme_id=sid,
                            batch_langs=[only_lang],
                            prompt=f_prompt,
                            est_in=plan.estimated_input_tokens_per_call,
                            est_out=max(1, plan.per_language_estimated_output_tokens[only_lang] // len(groups)),
                        )
                        if parsed_part and isinstance(parsed_part.get(only_lang), dict):
                            assembled.update(parsed_part[only_lang])
                    if assembled:
                        raw_by_lang[only_lang] = assembled
                else:
                    # Batch translation + targeted retry ONLY for missing language keys
                    remaining = list(batch_langs)
                    for miss_attempt in range(max_missing_retries + 1):
                        if not remaining:
                            break
                        purpose = "translate" if miss_attempt == 0 else "missing_languages"
                        prompt = build_translation_prompt(sid, prompt_payload, remaining)
                        est_out = sum(plan.per_language_estimated_output_tokens[l] for l in remaining)
                        parsed = _invoke_with_accounting(
                            purpose=purpose,
                            scheme_id=sid,
                            batch_langs=remaining,
                            prompt=prompt,
                            est_in=plan.estimated_input_tokens_per_call,
                            est_out=est_out,
                        )
                        if parsed:
                            for l in list(remaining):
                                if isinstance(parsed.get(l), dict):
                                    raw_by_lang[l] = parsed[l]
                                    call_usage_by_lang[l] = {
                                        "call_number": ledger.calls_used,
                                        "model": chosen_model,
                                    }
                        remaining = [l for l in remaining if l not in raw_by_lang]

            # Validate & persist each target language atomically after completing scheme
            now_iso = datetime.now(timezone.utc).isoformat()
            for lang in needed:
                ov_data = overlays[lang]
                existing = ov_data["schemes"].get(sid)
                if not isinstance(existing, dict):
                    existing = {
                        "status": "pending",
                        "source_hash": cur_hash,
                        "approved_fields": None,
                        "pending_candidate": None,
                    }

                raw_fields = raw_by_lang.get(lang)
                if raw_fields is None:
                    cand = {
                        "fields": None,
                        "source_hash": cur_hash,
                        "model": chosen_model,
                        "updated_at": now_iso,
                        "validation_status": "needs_review",
                        "validation_errors": [f"Missing language key {lang!r} in model response"],
                        "validation_warnings": [],
                        "backtranslation_warnings": [],
                        "usage": call_usage_by_lang.get(lang),
                    }
                    existing["pending_candidate"] = cand
                    existing["source_hash"] = cur_hash
                    if not existing.get("approved_fields"):
                        existing["status"] = "needs_review"
                    else:
                        existing["status"] = "stale"
                    ov_data["schemes"][sid] = existing
                    save_language_overlay(overlay_dir, lang, ov_data)
                    continue

                restored = restore_full_translated_fields(raw_fields, aliases)
                val_res = validate_scheme_translation(scheme, lang, restored)
                errors = list(val_res.errors)
                warnings = list(val_res.warnings)
                back_warnings: list[str] = []

                if verify_backtranslation and val_res.valid:
                    bt_subset = {
                        k: str(restored.get(k) or "")
                        for k in ("eligibility_text", "benefit", "benefits_full")
                        if str(english_src.get(k) or "").strip() and str(restored.get(k) or "").strip()
                    }
                    if bt_subset:
                        bt_prompt = build_backtranslation_prompt(lang, bt_subset)
                        bt_parsed = _invoke_with_accounting(
                            purpose="backtranslation",
                            scheme_id=sid,
                            batch_langs=[lang],
                            prompt=bt_prompt,
                            est_in=450,
                            est_out=sum(len(v) for v in bt_subset.values()) // 3 + 100,
                        )
                        if not bt_parsed:
                            errors.append("backtranslation: malformed or missing JSON response")
                        else:
                            for fk, f_dst in bt_subset.items():
                                bt_res = compare_backtranslation(
                                    str(english_src[fk]),
                                    str(bt_parsed.get(fk) or ""),
                                    fk,
                                )
                                errors.extend(bt_res.errors)
                                back_warnings.extend(bt_res.warnings)

                val_status = "translated" if not errors else "needs_review"
                existing["pending_candidate"] = {
                    "fields": restored,
                    "source_hash": cur_hash,
                    "model": chosen_model,
                    "updated_at": now_iso,
                    "validation_status": val_status,
                    "validation_errors": errors,
                    "validation_warnings": warnings,
                    "backtranslation_warnings": back_warnings,
                    "usage": call_usage_by_lang.get(lang),
                }
                existing["source_hash"] = cur_hash
                # NEVER overwrite existing["approved_fields"] automatically
                if isinstance(existing.get("approved_fields"), dict):
                    existing["status"] = "stale"
                else:
                    existing["status"] = val_status

                ov_data["schemes"][sid] = existing
                save_language_overlay(overlay_dir, lang, ov_data)

    except ApiCallBudgetExceeded as exc:
        stopped_budget = True
        budget_msg = str(exc)

    cost_rep = compute_cost_report(ledger, config_path=config_path)
    cov_rep = compute_coverage_report(schemes, overlay_dir, tuple(languages))
    return RunResult(
        dry_run=False,
        model_id=chosen_model,
        model_status=model_status,
        schemes_considered=len(schemes),
        schemes_processed=processed_schemes,
        schemes_skipped=skipped_schemes,
        stopped_due_to_budget=stopped_budget,
        budget_message=budget_msg,
        coverage_report=cov_rep,
        cost_report=cost_rep,
        planned_batches=planned_batches,
    )
