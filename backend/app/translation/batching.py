"""Dynamic token-budget batching using central estimation & verified model limits."""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .config import TARGET_LANGUAGES, load_pricing_config
from .hashing import count_unique_prompt_chars, extract_unique_prompt_payload


@dataclass
class BatchPlan:
    scheme_id: str
    model_id: str
    unique_source_chars: int
    estimated_input_tokens_per_call: int
    per_language_estimated_output_tokens: dict[str, int]
    json_overhead_factor: float
    model_output_token_limit: int
    safe_budget_40pct: int
    effective_safe_budget: int
    batches: list[list[str]]  # list of language lists per API call
    batch_estimated_output_tokens: list[int]
    split_by_field_required: dict[str, list[list[str]]]  # lang -> list of field-group keys if single lang > budget


def compute_effective_safe_budget(model_id: str, config_path: str | None = None) -> tuple[int, int, int]:
    """Return (model_output_limit, budget_40pct, effective_budget_with_headroom)."""
    cfg = load_pricing_config(config_path)
    models = cfg["models"]
    est = cfg["estimation"]

    # Unknown model IDs fall back to conservative 65536 or explicit minimum verified Flash-Lite limit
    model_meta = models.get(model_id)
    output_limit = int(model_meta["output_token_limit"]) if model_meta else 65536

    safe_frac = float(est["safe_output_budget_fraction"])
    headroom_frac = float(est["extra_headroom_fraction"])
    budget_40 = int(output_limit * safe_frac)
    effective = int(output_limit * safe_frac * (1.0 - headroom_frac))
    return output_limit, budget_40, effective


def estimate_language_output_tokens(
    source_chars: int,
    lang: str,
    config_path: str | None = None,
) -> int:
    cfg = load_pricing_config(config_path)
    est = cfg["estimation"]
    chars_per_tok = float(est["english_chars_per_input_token"])
    json_overhead = float(est["json_overhead_factor"])
    factors = est.get("per_language_expansion_factors") or {}
    expansion = float(factors.get(lang, est["default_expansion_factor"]))

    en_tokens = math.ceil(source_chars / chars_per_tok) if source_chars > 0 else 0
    return math.ceil(en_tokens * expansion * json_overhead)


def plan_field_groups_for_language(
    scheme: dict[str, Any],
    lang: str,
    effective_budget: int,
    config_path: str | None = None,
) -> list[list[str]]:
    """If one language alone exceeds effective_budget, split its fields into sub-batches."""
    payload, _ = extract_unique_prompt_payload(scheme)
    groups: list[list[str]] = []
    current_group: list[str] = []
    current_tokens = 0

    for key, val in payload.items():
        if isinstance(val, str):
            f_chars = len(val)
        elif isinstance(val, dict):
            f_chars = sum(len(str(v)) for v in val.values())
        elif isinstance(val, list):
            f_chars = sum(len(str(item.get("title") or "")) + len(str(item.get("detail") or "")) for item in val)
        else:
            f_chars = 0

        f_tok = estimate_language_output_tokens(f_chars, lang, config_path)
        if current_group and current_tokens + f_tok > effective_budget:
            groups.append(current_group)
            current_group = [key]
            current_tokens = f_tok
        else:
            current_group.append(key)
            current_tokens += f_tok
    if current_group:
        groups.append(current_group)
    return groups


def plan_language_batches(
    scheme: dict[str, Any],
    languages: tuple[str, ...] | list[str] = TARGET_LANGUAGES,
    model_id: str = "gemini-3.1-flash-lite",
    config_path: str | None = None,
    max_langs_per_batch: int | None = None,
) -> BatchPlan:
    """Pack target languages into the fewest batches <= effective_safe_budget."""
    cfg = load_pricing_config(config_path)
    est = cfg["estimation"]
    chars_per_tok = float(est["english_chars_per_input_token"])
    prompt_overhead = int(est["prompt_overhead_tokens"])
    json_overhead = float(est["json_overhead_factor"])

    unique_chars = count_unique_prompt_chars(scheme)
    en_tokens = math.ceil(unique_chars / chars_per_tok) if unique_chars > 0 else 0
    input_tokens = en_tokens + prompt_overhead

    output_limit, safe_40, effective = compute_effective_safe_budget(model_id, config_path)
    per_lang_toks = {
        lang: estimate_language_output_tokens(unique_chars, lang, config_path)
        for lang in languages
    }

    split_by_field: dict[str, list[list[str]]] = {}
    batches: list[list[str]] = []
    batch_totals: list[int] = []

    packable: list[str] = []
    for lang in languages:
        if per_lang_toks[lang] > effective:
            split_by_field[lang] = plan_field_groups_for_language(scheme, lang, effective, config_path)
            batches.append([lang])
            batch_totals.append(per_lang_toks[lang])
        else:
            packable.append(lang)

    if packable:
        # First-Fit Decreasing packs into minimum batch count cleanly without ever exceeding effective
        sorted_langs = sorted(packable, key=lambda l: (-per_lang_toks[l], list(languages).index(l)))
        packed_bins: list[list[str]] = []
        packed_sums: list[int] = []
        for lang in sorted_langs:
            need = per_lang_toks[lang]
            placed = False
            for idx, cur_sum in enumerate(packed_sums):
                under_count = (
                    max_langs_per_batch is None or len(packed_bins[idx]) < max_langs_per_batch
                )
                if under_count and cur_sum + need <= effective:
                    packed_bins[idx].append(lang)
                    packed_sums[idx] += need
                    placed = True
                    break
            if not placed:
                packed_bins.append([lang])
                packed_sums.append(need)

        # Preserve original canonical language order inside each batch
        lang_order = {l: i for i, l in enumerate(languages)}
        for b, bsum in zip(packed_bins, packed_sums):
            b.sort(key=lambda l: lang_order[l])
            batches.append(b)
            batch_totals.append(bsum)

    return BatchPlan(
        scheme_id=str(scheme.get("id") or ""),
        model_id=model_id,
        unique_source_chars=unique_chars,
        estimated_input_tokens_per_call=input_tokens,
        per_language_estimated_output_tokens=per_lang_toks,
        json_overhead_factor=json_overhead,
        model_output_token_limit=output_limit,
        safe_budget_40pct=safe_40,
        effective_safe_budget=effective,
        batches=batches,
        batch_estimated_output_tokens=batch_totals,
        split_by_field_required=split_by_field,
    )
