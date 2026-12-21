"""Scheme translation runner, Gemini client wrapper, timeout batch splitting, and 429 retry."""
from __future__ import annotations

import json
import logging
import math
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Protocol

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
from .priority import load_priority_schemes
from .validator import compare_backtranslation, validate_scheme_translation

log = logging.getLogger(__name__)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEMO_DATASET_PATH = REPO_ROOT / "data" / "rules" / "demo_schemes.json"
MASTER_DATASET_PATH = REPO_ROOT / "data" / "schemes" / "processed" / "master_schemes.json"


@dataclass
class ClientCallResponse:
    text: str
    usage_metadata: dict[str, Any] | None = None


def _sanitize_error_message(raw_msg: str, api_key: str | None = None) -> str:
    """Strip any credential/API-key substrings from error text before logging or storing."""
    cleaned = str(raw_msg or "")
    if api_key and api_key in cleaned:
        cleaned = cleaned.replace(api_key, "[REDACTED]")
    cleaned = re.sub(r"AIza[0-9A-Za-z_-]{10,}", "[REDACTED_KEY]", cleaned)
    cleaned = re.sub(r"(?i)(x-goog-api-key|authorization|api_key)\s*[:=]\s*[^\s,;\"']+", r"\1=[REDACTED]", cleaned)
    return cleaned[:400]


def _extract_http_status(exc: Exception) -> int | str | None:
    for attr in ("code", "status_code", "http_status"):
        val = getattr(exc, attr, None)
        if isinstance(val, int) and val > 0:
            return val
    msg = str(exc)
    if re.search(r"\b504\b|DEADLINE_EXCEEDED", msg, re.IGNORECASE):
        return 504
    if re.search(r"\b429\b|RESOURCE_EXHAUSTED", msg, re.IGNORECASE):
        return 429
    m = re.search(r"\b(4\d\d|5\d\d)\b", msg)
    if m:
        return int(m.group(1))
    return None


def _is_timeout_or_504(exc: Exception) -> bool:
    if isinstance(exc, TimeoutError):
        return True
    if type(exc).__name__ in {"ReadTimeout", "ConnectTimeout", "TimeoutException", "DeadlineExceeded", "TimeoutError"}:
        return True
    status = _extract_http_status(exc)
    if status == 504:
        return True
    msg = str(exc).upper()
    return "DEADLINE_EXCEEDED" in msg or "TIMED OUT" in msg or "TIMEOUT" in msg


def _is_rate_limit_429(exc: Exception) -> bool:
    if _extract_http_status(exc) == 429:
        return True
    msg = str(exc).upper()
    return "429" in msg or "RESOURCE_EXHAUSTED" in msg or "RATE LIMIT" in msg


def _is_service_unavailable_503(exc: Exception) -> bool:
    if _extract_http_status(exc) == 503:
        return True
    msg = str(exc).upper()
    return "503" in msg or "UNAVAILABLE" in msg


def _split_language_group(langs: list[str], divisor: int = 2) -> list[list[str]]:
    """Split a failed language batch into smaller non-empty groups (e.g. 12 -> 6 -> 3)."""
    if len(langs) <= 1:
        return [list(langs)] if langs else []
    k = max(2, min(int(divisor), len(langs)))
    chunk_size = math.ceil(len(langs) / k)
    return [langs[i : i + chunk_size] for i in range(0, len(langs), chunk_size)]


def _merge_usage_metadata(msg: Any) -> dict[str, Any] | None:
    """Collect LangChain usage_metadata and enrich with raw SDK thinking fields if present."""
    usage = getattr(msg, "usage_metadata", None)
    resp_meta = getattr(msg, "response_metadata", None) or {}
    raw_usage = resp_meta.get("usage_metadata") if isinstance(resp_meta, dict) else None

    merged: dict[str, Any] = {}
    if isinstance(raw_usage, dict):
        merged.update(raw_usage)
    if isinstance(usage, dict):
        merged.update(usage)
    return merged or None


class TranslationClient(Protocol):
    def generate_json(
        self,
        *,
        model_id: str,
        prompt: str,
        lowest_thinking_level: str | None,
        max_output_tokens: int | None = None,
        timeout: float | None = None,
    ) -> ClientCallResponse:
        ...


class GeminiTranslationClient:
    """Live LangChain Gemini wrapper (never invoked in mocked tests or dry runs)."""

    def __init__(self, api_key: str | None = None, timeout: int = 180) -> None:
        self._api_key = api_key if api_key is not None else settings.google_api_key
        self._timeout = timeout

    def generate_json(
        self,
        *,
        model_id: str,
        prompt: str,
        lowest_thinking_level: str | None,
        max_output_tokens: int | None = None,
        timeout: float | None = None,
    ) -> ClientCallResponse:
        if not self._api_key:
            raise RuntimeError("GOOGLE_API_KEY is not configured")

        from langchain_google_genai import ChatGoogleGenerativeAI

        effective_timeout = timeout if timeout is not None else self._timeout
        kwargs: dict[str, Any] = {
            "model": model_id,
            "google_api_key": self._api_key,
            "max_retries": 0,  # retries & splits are explicitly accounted for in ApiCallLedger
            "timeout": effective_timeout,
            "response_mime_type": "application/json",
        }
        if max_output_tokens is not None:
            kwargs["max_output_tokens"] = int(max_output_tokens)
        if lowest_thinking_level:
            # Verified against langchain-google-genai 4.6.0: thinking_config builds GenerateContentConfig.thinking_config
            kwargs["thinking_config"] = {"thinking_level": lowest_thinking_level}
        else:
            kwargs["temperature"] = 0.1

        try:
            llm = ChatGoogleGenerativeAI(**kwargs)
            msg = llm.invoke(prompt)
        except Exception as exc:
            sanitized = _sanitize_error_message(str(exc), self._api_key)
            if sanitized != str(exc):
                raise RuntimeError(f"{type(exc).__name__}: {sanitized}") from None
            raise

        content = msg.content
        if isinstance(content, list):
            content = "".join(
                block.get("text", "") if isinstance(block, dict) else str(block)
                for block in content
            )
        return ClientCallResponse(text=str(content), usage_metadata=_merge_usage_metadata(msg))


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
        "1. Translate naturally and accurately into each requested target language. Write ALL running text "
        "in that target language's native script (including transliterating words like 'Aadhaar' into the "
        "target script unless inside a quoted English portal button label from the source).\n"
        "2. Never introduce another Indic script word, syllable, or combining mark into running text "
        "(for example, never put Devanagari words or letters like 'योग्य' or 'लायक' inside Telugu, Tamil, "
        "Kannada, Malayalam, Bengali, Gujarati, Punjabi, Odia, Urdu, or Assamese text).\n"
        "3. Keep Latin characters ONLY for: official acronyms/abbreviations (e.g., PM-KISAN, OTP, UIDAI, "
        "DBT, CSC, VLE, AICTE, PMFBY, AB-PMJAY, OBC, SC, ST, EBC, DNT, BPL, MSME, UDID, IFSC, ID), "
        "URLs/domains, official scheme names on 'name', and quoted portal button labels copied verbatim "
        "from the source (e.g., \"New Farmer Registration\", \"Submit\"). NEVER leave ordinary English nouns "
        "untranslated (e.g., Portal, documents, passbook, Centres, Survey, Bank, step), and NEVER add "
        "parenthetical English glosses such as '(acknowledgement number)'.\n"
        "4. Step titles: ONLY if a source step title literally matches 'Step <number>' (e.g., 'Step 1', "
        "'Step 2'), keep that exact string unchanged. For descriptive step titles (e.g., 'Check eligibility', "
        "'Collect documents', 'Keep the receipt'), translate the title naturally into the target language's "
        "native script — NEVER replace descriptive titles with 'Step 1', 'Step 2', etc. Preserve exact step "
        "count and order.\n"
        "5. Preserve ALL amounts, numerical values (with Western digits 0-9), dates, years, percentages, "
        "limits, conditions, document identifiers, phone/helpline numbers, and scheme IDs exactly. Keep "
        "'Rs'/'Rs.' and the rupee sign ('₹') exactly as represented in the source.\n"
        "6. For 'name', keep the official English scheme name/acronym recognizable alongside the native translation.\n"
        "7. Preserve negation, exclusions, and eligibility thresholds without altering meaning or inventing missing information.\n"
        "8. Preserve exact JSON structure, required fields, 'documents' keys, and 'steps' array count and order.\n"
        "9. Return ONLY a valid JSON object keyed by exact language code: "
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
    elif dataset == "master":
        records = json.loads(MASTER_DATASET_PATH.read_text(encoding="utf-8"))
    elif dataset == "priority":
        master_records = json.loads(MASTER_DATASET_PATH.read_text(encoding="utf-8"))
        records = load_priority_schemes(master_records)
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
    effective_request_params: dict[str, Any] = field(default_factory=dict)
    unfinished_languages: dict[str, list[str]] = field(default_factory=dict)
    failed_requests: list[dict[str, Any]] = field(default_factory=list)


def run_translation_pipeline(
    *,
    schemes: list[dict[str, Any]],
    languages: tuple[str, ...] | list[str] = TARGET_LANGUAGES,
    overlay_dir: Path = DEFAULT_TRANSLATIONS_DIR,
    model_id: str | None = None,
    max_api_calls: int | None = None,
    dry_run: bool = False,
    verify_backtranslation: bool = False,
    backtranslation_languages: tuple[str, ...] | list[str] | None = None,
    backtranslation_fields: tuple[str, ...] = ("eligibility_text", "benefit", "benefits_full"),
    client: TranslationClient | None = None,
    timeout_seconds: int = 180,
    retry_429_backoff_seconds: float = 5.0,
    max_429_retries: int = 1,
    retry_503_backoff_seconds: float = 10.0,
    max_503_retries: int = 1,
    max_missing_retries: int = 2,
    split_group_divisor: int = 2,
    max_langs_per_batch: int | None = None,
    sleep_fn: Callable[[float], None] = time.sleep,
    config_path: str | None = None,
) -> RunResult:
    """Execute or dry-run scheme translations cleanly while respecting budgets, splitting, and approved snapshots."""
    chosen_model, lowest_thinking, model_status = resolve_model_settings(model_id, config_path)
    if model_status.startswith("deprecated"):
        log.warning("Selected model %s has status %s", chosen_model, model_status)

    _, _, default_safe_budget = compute_effective_safe_budget(chosen_model, config_path)
    effective_params = {
        "model_id": chosen_model,
        "thinking_config": {"thinking_level": lowest_thinking} if lowest_thinking else None,
        "temperature": None if lowest_thinking else 0.1,
        "max_output_tokens": default_safe_budget,
        "timeout_seconds": timeout_seconds,
        "response_mime_type": "application/json",
        "retry_429_backoff_seconds": retry_429_backoff_seconds,
        "max_429_retries": max_429_retries,
        "retry_503_backoff_seconds": retry_503_backoff_seconds,
        "max_503_retries": max_503_retries,
        "split_group_divisor": split_group_divisor,
        "max_langs_per_batch": max_langs_per_batch,
    }
    log.info("Translation effective params: %s", json.dumps(effective_params))

    overlays = {lang: load_language_overlay(overlay_dir, lang) for lang in languages}
    ledger = ApiCallLedger(max_api_calls=max_api_calls)
    dry_estimates: list[dict[str, Any]] = []
    planned_batches: list[dict[str, Any]] = []
    unfinished_languages: dict[str, list[str]] = {}
    failed_requests: list[dict[str, Any]] = []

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
            plan = plan_language_batches(
                scheme,
                needed,
                chosen_model,
                config_path,
                max_langs_per_batch=max_langs_per_batch,
            )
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
            effective_request_params=effective_params,
        )

    active_client = client or GeminiTranslationClient(timeout=timeout_seconds)
    bt_lang_set = set(backtranslation_languages) if backtranslation_languages is not None else set(languages)

    def _remaining_budget() -> int | None:
        if ledger.max_api_calls is None:
            return None
        return max(0, ledger.max_api_calls - ledger.calls_used)

    def _single_attempt(
        *,
        purpose: str,
        scheme_id: str,
        batch_langs: list[str],
        prompt: str,
        est_in: int,
        est_out: int,
        max_out_tokens: int,
        batch_role: str = "single",
        parent_call_number: int | None = None,
        retry_index: int = 0,
        retries_429_used: int = 0,
        retries_503_used: int = 0,
        retried: bool = False,
    ) -> tuple[dict[str, Any] | None, Any, str | None, int | None]:
        """Execute one accounted API attempt and handle HTTP 429 / 503 within strict caps; never retry other errors blindly."""
        rec = ledger.reserve_call(
            model_id=chosen_model,
            purpose=purpose,
            scheme_id=scheme_id,
            languages=batch_langs,
            retry_index=retry_index,
            estimated_input_tokens=est_in,
            estimated_output_tokens=est_out,
            batch_role=batch_role,
            parent_call_number=parent_call_number,
            retried=retried,
        )
        t0 = time.monotonic()
        try:
            resp = active_client.generate_json(
                model_id=chosen_model,
                prompt=prompt,
                lowest_thinking_level=lowest_thinking,
                max_output_tokens=max_out_tokens,
                timeout=timeout_seconds,
            )
            dur = time.monotonic() - t0
            ledger.record_measurement(rec, resp.usage_metadata)
            parsed = _parse_json_object(resp.text)
            if parsed is None:
                ledger.record_outcome(
                    rec,
                    status="error",
                    duration_seconds=dur,
                    http_status=200,
                    error_type="MalformedJSON",
                    error_message="Model response was not a valid JSON object",
                )
                failed_requests.append({
                    "call_number": rec.call_number,
                    "scheme_id": scheme_id,
                    "languages": list(batch_langs),
                    "error_type": "MalformedJSON",
                    "http_status": 200,
                })
                return None, rec, "malformed", 200
            ledger.record_outcome(rec, status="ok", duration_seconds=dur, http_status=200)
            return parsed, rec, None, 200
        except ApiCallBudgetExceeded:
            raise
        except Exception as exc:
            dur = time.monotonic() - t0
            http_status = _extract_http_status(exc)
            sanitized = _sanitize_error_message(str(exc), settings.google_api_key)
            if _is_timeout_or_504(exc):
                kind = "timeout"
                http_status = 504
            elif _is_rate_limit_429(exc):
                kind = "429"
                http_status = 429
            elif _is_service_unavailable_503(exc):
                kind = "503"
                http_status = 503
            else:
                kind = "error"

            ledger.record_outcome(
                rec,
                status="error",
                duration_seconds=dur,
                http_status=http_status,
                error_type=type(exc).__name__,
                error_message=sanitized,
                split_triggered=(kind == "timeout"),
            )
            failed_requests.append({
                "call_number": rec.call_number,
                "scheme_id": scheme_id,
                "languages": list(batch_langs),
                "error_type": type(exc).__name__,
                "http_status": http_status,
                "error_message": sanitized,
            })
            log.warning(
                "Translation call #%d failed (%s, langs=%s, kind=%s): %s",
                rec.call_number,
                scheme_id,
                batch_langs,
                kind,
                type(exc).__name__,
            )
            if kind == "429" and retries_429_used < max_429_retries:
                ledger.ensure_budget("retry", scheme_id)
                sleep_fn(retry_429_backoff_seconds)
                return _single_attempt(
                    purpose="retry",
                    scheme_id=scheme_id,
                    batch_langs=batch_langs,
                    prompt=prompt,
                    est_in=est_in,
                    est_out=est_out,
                    max_out_tokens=max_out_tokens,
                    batch_role=batch_role,
                    parent_call_number=rec.call_number,
                    retry_index=retry_index + 1,
                    retries_429_used=retries_429_used + 1,
                    retries_503_used=retries_503_used,
                    retried=True,
                )
            if kind == "503" and retries_503_used < max_503_retries:
                ledger.ensure_budget("retry_503", scheme_id)
                sleep_fn(retry_503_backoff_seconds)
                return _single_attempt(
                    purpose="retry_503",
                    scheme_id=scheme_id,
                    batch_langs=batch_langs,
                    prompt=prompt,
                    est_in=est_in,
                    est_out=est_out,
                    max_out_tokens=max_out_tokens,
                    batch_role=batch_role,
                    parent_call_number=rec.call_number,
                    retry_index=retry_index + 1,
                    retries_429_used=retries_429_used,
                    retries_503_used=retries_503_used + 1,
                    retried=True,
                )
            return None, rec, kind, http_status

    def _translate_group(
        *,
        scheme_id: str,
        prompt_payload: dict[str, Any],
        langs: list[str],
        plan: Any,
        raw_by_lang: dict[str, dict[str, Any]],
        call_usage_by_lang: dict[str, dict[str, Any]],
        call_records_by_lang: dict[str, list[Any]],
        purpose: str = "translate",
        batch_role: str = "single",
        parent_call_number: int | None = None,
        field_subset: list[str] | None = None,
    ) -> None:
        prompt = build_translation_prompt(scheme_id, prompt_payload, langs, field_subset=field_subset)
        est_out = sum(plan.per_language_estimated_output_tokens.get(l, 500) for l in langs)
        if field_subset is not None and len(prompt_payload) > 0:
            est_out = max(1, (est_out * len(field_subset)) // len(prompt_payload))

        parsed, rec, err_kind, _ = _single_attempt(
            purpose=purpose,
            scheme_id=scheme_id,
            batch_langs=langs,
            prompt=prompt,
            est_in=plan.estimated_input_tokens_per_call,
            est_out=est_out,
            max_out_tokens=plan.effective_safe_budget,
            batch_role=batch_role,
            parent_call_number=parent_call_number,
        )

        if err_kind == "timeout":
            if len(langs) > 1:
                child_groups = _split_language_group(langs, divisor=split_group_divisor)
                rem = _remaining_budget()
                if rem is not None and rem < len(child_groups):
                    raise ApiCallBudgetExceeded(
                        f"Remaining budget ({rem}) cannot accommodate {len(child_groups)}-way split for {scheme_id} langs={langs}"
                    )
                for child_langs in child_groups:
                    _translate_group(
                        scheme_id=scheme_id,
                        prompt_payload=prompt_payload,
                        langs=child_langs,
                        plan=plan,
                        raw_by_lang=raw_by_lang,
                        call_usage_by_lang=call_usage_by_lang,
                        call_records_by_lang=call_records_by_lang,
                        purpose="translate_split",
                        batch_role="child",
                        parent_call_number=rec.call_number,
                        field_subset=field_subset,
                    )
                return
            if len(langs) == 1 and field_subset is None and len(prompt_payload) > 1:
                keys = list(prompt_payload.keys())
                mid = math.ceil(len(keys) / 2)
                subgroups = [keys[:mid], keys[mid:]]
                rem = _remaining_budget()
                if rem is not None and rem < len(subgroups):
                    raise ApiCallBudgetExceeded(
                        f"Remaining budget ({rem}) cannot accommodate 2-way field split for {scheme_id} lang={langs[0]}"
                    )
                only_lang = langs[0]
                assembled: dict[str, Any] = {}
                for fgroup in subgroups:
                    sub_raw: dict[str, dict[str, Any]] = {}
                    _translate_group(
                        scheme_id=scheme_id,
                        prompt_payload=prompt_payload,
                        langs=[only_lang],
                        plan=plan,
                        raw_by_lang=sub_raw,
                        call_usage_by_lang=call_usage_by_lang,
                        call_records_by_lang=call_records_by_lang,
                        purpose="translate_field_group",
                        batch_role="child",
                        parent_call_number=rec.call_number,
                        field_subset=fgroup,
                    )
                    if only_lang in sub_raw:
                        assembled.update(sub_raw[only_lang])
                if assembled:
                    raw_by_lang[only_lang] = assembled
                return
            # Single-language single-field timeout: do not resend identical request
            return

        if parsed is None:
            return

        found_any: list[str] = []
        for l in langs:
            if isinstance(parsed.get(l), dict):
                raw_by_lang[l] = parsed[l]
                found_any.append(l)
                call_usage_by_lang[l] = {
                    "call_number": rec.call_number,
                    "model": chosen_model,
                }
                call_records_by_lang.setdefault(l, []).append(rec)

        missing = [l for l in langs if l not in raw_by_lang]
        if missing and field_subset is None and max_missing_retries > 0:
            rem = _remaining_budget()
            if rem is not None and rem == 0:
                return
            _translate_group(
                scheme_id=scheme_id,
                prompt_payload=prompt_payload,
                langs=missing,
                plan=plan,
                raw_by_lang=raw_by_lang,
                call_usage_by_lang=call_usage_by_lang,
                call_records_by_lang=call_records_by_lang,
                purpose="missing_languages",
                batch_role="child" if parent_call_number or found_any else batch_role,
                parent_call_number=rec.call_number,
                field_subset=None,
            )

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
            plan = plan_language_batches(
                scheme,
                needed,
                chosen_model,
                config_path,
                max_langs_per_batch=max_langs_per_batch,
            )
            planned_batches.append({
                "scheme_id": plan.scheme_id,
                "needed_languages": needed,
                "batches": plan.batches,
                "estimated_input_tokens_per_call": plan.estimated_input_tokens_per_call,
                "batch_estimated_output_tokens": plan.batch_estimated_output_tokens,
                "effective_safe_budget": plan.effective_safe_budget,
                "split_by_field_required": plan.split_by_field_required,
            })
            raw_by_lang: dict[str, dict[str, Any]] = {}
            call_usage_by_lang: dict[str, dict[str, Any]] = {}
            call_records_by_lang: dict[str, list[Any]] = {}

            try:
                for batch_langs in plan.batches:
                    if len(batch_langs) == 1 and batch_langs[0] in plan.split_by_field_required:
                        only_lang = batch_langs[0]
                        assembled: dict[str, Any] = {}
                        groups = plan.split_by_field_required[only_lang]
                        for fgroup in groups:
                            sub_raw: dict[str, dict[str, Any]] = {}
                            _translate_group(
                                scheme_id=sid,
                                prompt_payload=prompt_payload,
                                langs=[only_lang],
                                plan=plan,
                                raw_by_lang=sub_raw,
                                call_usage_by_lang=call_usage_by_lang,
                                call_records_by_lang=call_records_by_lang,
                                purpose="translate_field_group",
                                batch_role="single",
                                field_subset=fgroup,
                            )
                            if only_lang in sub_raw:
                                assembled.update(sub_raw[only_lang])
                        if assembled:
                            raw_by_lang[only_lang] = assembled
                    else:
                        _translate_group(
                            scheme_id=sid,
                            prompt_payload=prompt_payload,
                            langs=list(batch_langs),
                            plan=plan,
                            raw_by_lang=raw_by_lang,
                            call_usage_by_lang=call_usage_by_lang,
                            call_records_by_lang=call_records_by_lang,
                            purpose="translate",
                            batch_role="single",
                        )
            except ApiCallBudgetExceeded as exc:
                stopped_budget = True
                budget_msg = str(exc)

            # Persist any completed languages even if budget stopped mid-scheme
            now_iso = datetime.now(timezone.utc).isoformat()
            missing_for_scheme = [l for l in needed if l not in raw_by_lang]
            if missing_for_scheme:
                unfinished_languages[sid] = missing_for_scheme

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
                    # Do not write failure placeholders for schemes/batches skipped due to budget exhaustion before any attempt
                    if stopped_budget and not any(r.scheme_id == sid for r in ledger.records):
                        continue
                    cand = {
                        "fields": None,
                        "source_hash": cur_hash,
                        "model": chosen_model,
                        "updated_at": now_iso,
                        "validation_status": "needs_review",
                        "validation_errors": [f"Translation unavailable or failed for {lang!r}"],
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

                bt_ready = val_res.valid or (
                    backtranslation_languages is not None
                    and lang in bt_lang_set
                    and not any(e.startswith(backtranslation_fields) for e in errors)
                )
                if verify_backtranslation and bt_ready and lang in bt_lang_set and not stopped_budget:
                    bt_subset = {
                        k: str(restored.get(k) or "")
                        for k in backtranslation_fields
                        if str(english_src.get(k) or "").strip() and str(restored.get(k) or "").strip()
                    }
                    if bt_subset:
                        bt_prompt = build_backtranslation_prompt(lang, bt_subset)
                        try:
                            bt_parsed, bt_rec, _, _ = _single_attempt(
                                purpose="backtranslation",
                                scheme_id=sid,
                                batch_langs=[lang],
                                prompt=bt_prompt,
                                est_in=450,
                                est_out=sum(len(v) for v in bt_subset.values()) // 3 + 100,
                                max_out_tokens=default_safe_budget,
                                batch_role="single",
                            )
                        except ApiCallBudgetExceeded as exc:
                            stopped_budget = True
                            budget_msg = str(exc)
                            bt_parsed = None
                            bt_rec = None

                        if bt_rec is not None and bt_rec.status == "ok":
                            ledger.record_outcome(bt_rec, status="ok", saved_output=True)
                        if not bt_parsed:
                            errors.append("backtranslation: failed, missing, or malformed JSON response")
                        else:
                            for fk in bt_subset:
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
                for rec_item in call_records_by_lang.get(lang, []):
                    ledger.record_outcome(rec_item, status=rec_item.status, saved_output=True)

            if stopped_budget:
                break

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
        effective_request_params=effective_params,
        unfinished_languages=unfinished_languages,
        failed_requests=failed_requests,
    )


def revalidate_overlays(
    *,
    schemes: list[dict[str, Any]],
    languages: tuple[str, ...] | list[str] = TARGET_LANGUAGES,
    overlay_dir: Path = DEFAULT_TRANSLATIONS_DIR,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Offline re-validation of existing pending_candidate translations (0 Gemini API calls).

    Never modifies approved_fields, never promotes entries to 'verified', and never regenerates text.
    """
    now_iso = datetime.now(timezone.utc).isoformat()
    revalidated = 0
    skipped = 0
    stale_count = 0
    transitions: list[dict[str, Any]] = []

    for lang in languages:
        ov_data = load_language_overlay(overlay_dir, lang)
        modified = False

        for scheme in schemes:
            sid = str(scheme["id"])
            entry = ov_data["schemes"].get(sid)
            if not isinstance(entry, dict):
                skipped += 1
                continue

            cur_hash = compute_source_hash(scheme)
            approved = entry.get("approved_fields")
            cand = entry.get("pending_candidate")

            if not isinstance(cand, dict) or not isinstance(cand.get("fields"), dict):
                # Preserve existing approved/failed entries without regenerating
                skipped += 1
                continue

            old_entry_status = entry.get("status")
            old_val_status = cand.get("validation_status")

            if cand.get("source_hash") != cur_hash:
                stale_count += 1
                if old_entry_status != "stale":
                    entry["status"] = "stale"
                    modified = True
                    transitions.append({
                        "scheme_id": sid,
                        "lang": lang,
                        "from": old_entry_status,
                        "to": "stale",
                        "reason": "source_hash_mismatch",
                    })
                continue

            val_res = validate_scheme_translation(scheme, lang, cand["fields"])
            new_val_status = val_res.status  # "translated" or "needs_review"; NEVER "verified"
            cand["validation_status"] = new_val_status
            cand["validation_errors"] = list(val_res.errors)
            cand["validation_warnings"] = list(val_res.warnings)
            cand["revalidated_at"] = now_iso

            if isinstance(approved, dict) and isinstance(approved.get("fields"), dict):
                # Approved snapshot stays completely immutable; derive stale vs verified only from approved_source_hash
                new_entry_status = "stale" if approved.get("approved_source_hash") != cur_hash else "verified"
            else:
                new_entry_status = new_val_status

            entry["status"] = new_entry_status
            modified = True
            revalidated += 1
            if old_val_status != new_val_status or old_entry_status != new_entry_status:
                transitions.append({
                    "scheme_id": sid,
                    "lang": lang,
                    "from": old_entry_status,
                    "to": new_entry_status,
                    "errors_after": len(val_res.errors),
                })

        if modified and not dry_run:
            save_language_overlay(overlay_dir, lang, ov_data)

    cov_rep = compute_coverage_report(schemes, overlay_dir, tuple(languages))
    return {
        "revalidate_only": True,
        "dry_run": dry_run,
        "api_calls_made": 0,
        "revalidated_entries": revalidated,
        "skipped_entries": skipped,
        "stale_entries": stale_count,
        "transitions": transitions,
        "coverage_report": cov_rep,
    }
