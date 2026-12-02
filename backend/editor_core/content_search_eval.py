"""Pure evaluation metrics for labeled content retrieval and sound event uncertainty."""
from __future__ import annotations

import math
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence


def _finite_float(value: Any, default: Optional[float] = None) -> Optional[float]:
    if isinstance(value, bool) or value is None:
        return default
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return default
    return parsed if math.isfinite(parsed) else default


def match_expected_item(
    result: Dict[str, Any],
    expected: Dict[str, Any],
    tolerance_s: float = 2.0,
) -> bool:
    """Return True when a search result matches the labeled asset, kind and time window."""
    if not isinstance(result, dict) or not isinstance(expected, dict):
        return False
    if result.get("assetId") != expected.get("assetId"):
        return False
    expected_kind = expected.get("kind")
    if expected_kind and result.get("kind") != expected_kind:
        return False
    r_start = _finite_float(result.get("start"))
    r_end = _finite_float(result.get("end"), r_start)
    e_start = _finite_float(expected.get("start"))
    e_end = _finite_float(expected.get("end"), e_start)
    if r_start is None or r_end is None or e_start is None or e_end is None:
        return False
    if r_end < r_start:
        r_start, r_end = r_end, r_start
    if e_end < e_start:
        e_start, e_end = e_end, e_start
    tol = max(0.0, float(tolerance_s))
    return (r_start <= e_end + tol and r_end >= e_start - tol) or abs(r_start - e_start) <= tol


def evaluate_retrieval_corpus(
    search_fn: Callable[[str, str, bool, int], Sequence[Dict[str, Any]]],
    queries: Iterable[Dict[str, Any]],
    *,
    k: int = 5,
    tolerance_s: float = 2.0,
) -> Dict[str, Any]:
    """Evaluate retrieval quality, asset/time accuracy, and origin exposure on a labeled corpus."""
    k = max(1, int(k))
    tol = max(0.0, float(tolerance_s))
    pos_count = 0
    neg_count = 0
    hit1 = 0
    hitk = 0
    asset_hits = 0
    time_hits = 0
    mrr_sum = 0.0
    prec_sum = 0.0
    rec_sum = 0.0
    false_positives = 0
    total_returned = 0
    origin_exposed = 0
    details: List[Dict[str, Any]] = []

    for item in queries:
        query_text = str(item.get("query") or "")
        kind = str(item.get("kind") or "all")
        semantic = bool(item.get("semantic", False))
        expected_list = list(item.get("expected") or [])
        results = list(search_fn(query_text, kind, semantic, k) or [])[:k]

        total_returned += len(results)
        origin_exposed += sum(1 for r in results if str(r.get("origin") or "").strip())

        if not expected_list:
            neg_count += 1
            fp = len(results) > 0
            if fp:
                false_positives += 1
            details.append({"query": query_text, "kind": kind, "negative": True, "returned": len(results), "passed": not fp})
            continue

        pos_count += 1
        matched_expected = set()
        relevant_positions: List[int] = []
        asset_hit = any(
            any(r.get("assetId") == exp.get("assetId") for exp in expected_list)
            for r in results
        )
        for idx, res in enumerate(results, start=1):
            hit_here = False
            for exp_idx, exp in enumerate(expected_list):
                if match_expected_item(res, exp, tol):
                    hit_here = True
                    matched_expected.add(exp_idx)
            if hit_here:
                relevant_positions.append(idx)

        if 1 in relevant_positions:
            hit1 += 1
        if relevant_positions:
            hitk += 1
            time_hits += 1
            mrr_sum += 1.0 / relevant_positions[0]
        if asset_hit:
            asset_hits += 1

        prec_sum += len(relevant_positions) / len(results) if results else 0.0
        rec_sum += len(matched_expected) / len(expected_list)
        details.append({
            "query": query_text,
            "kind": kind,
            "negative": False,
            "returned": len(results),
            "firstRank": relevant_positions[0] if relevant_positions else None,
            "matchedExpected": len(matched_expected),
            "expectedCount": len(expected_list),
        })

    denom = pos_count or 1
    return {
        "positiveQueries": pos_count,
        "negativeQueries": neg_count,
        "k": k,
        "hitAt1": round(hit1 / denom, 4),
        "hitAtK": round(hitk / denom, 4),
        "precisionAtK": round(prec_sum / denom, 4),
        "recallAtK": round(rec_sum / denom, 4),
        "mrr": round(mrr_sum / denom, 4),
        "assetAccuracy": round(asset_hits / denom, 4),
        "timeAccuracy": round(time_hits / denom, 4),
        "originExposedRate": round(origin_exposed / total_returned, 4) if total_returned else 1.0,
        "falsePositiveRate": round(false_positives / neg_count, 4) if neg_count else 0.0,
        "details": details,
    }


def evaluate_sound_events(
    search_fn: Callable[[str, str, bool, int], Sequence[Dict[str, Any]]],
    queries: Iterable[Dict[str, Any]],
    *,
    k: int = 5,
    tolerance_s: float = 2.0,
    low_confidence_threshold: float = 0.5,
) -> Dict[str, Any]:
    """Evaluate sound event retrieval, uncertainty exposure, and confidence calibration."""
    k = max(1, int(k))
    tol = max(0.0, float(tolerance_s))
    low_thr = max(0.0, min(1.0, float(low_confidence_threshold)))

    tp = 0
    fp = 0
    fn = 0
    total_sound_results = 0
    uncertainty_exposed = 0
    low_conf_total = 0
    low_conf_flagged = 0
    conf_outcomes: List[tuple[float, float]] = []
    details: List[Dict[str, Any]] = []

    for item in queries:
        query_text = str(item.get("query") or "")
        semantic = bool(item.get("semantic", False))
        expected_list = list(item.get("expected") or [])
        results = list(search_fn(query_text, "sound", semantic, k) or [])[:k]

        matched_expected = set()
        query_tp = 0
        query_fp = 0
        for res in results:
            total_sound_results += 1
            unc = _finite_float(res.get("uncertainty"))
            conf = _finite_float(res.get("confidence"))
            has_uncertainty = (
                unc is not None
                and 0.0 <= unc <= 1.0
                and bool(res.get("uncertaintyLevel"))
                and bool(res.get("uncertaintyLabel"))
            )
            if has_uncertainty:
                uncertainty_exposed += 1

            matched_any = False
            for exp_idx, exp in enumerate(expected_list):
                if match_expected_item(res, {**exp, "kind": exp.get("kind") or "sound"}, tol):
                    matched_any = True
                    matched_expected.add(exp_idx)
            if matched_any:
                query_tp += 1
            else:
                query_fp += 1

            if conf is not None:
                conf = max(0.0, min(1.0, conf))
                conf_outcomes.append((conf, 1.0 if matched_any else 0.0))
                if conf < low_thr:
                    low_conf_total += 1
                    if (
                        unc is not None
                        and unc > (1.0 - low_thr) - 1e-9
                        and res.get("uncertaintyLevel") in ("media", "alta")
                    ):
                        low_conf_flagged += 1

        query_fn = max(0, len(expected_list) - len(matched_expected))
        tp += query_tp
        fp += query_fp
        fn += query_fn
        details.append({
            "query": query_text,
            "tp": query_tp,
            "fp": query_fp,
            "fn": query_fn,
            "returned": len(results),
        })

    precision = tp / (tp + fp) if (tp + fp) else 1.0
    recall = tp / (tp + fn) if (tp + fn) else 1.0
    f1 = (2.0 * precision * recall / (precision + recall)) if (precision + recall) else 0.0

    brier = (
        sum((c - y) ** 2 for c, y in conf_outcomes) / len(conf_outcomes)
        if conf_outcomes
        else 0.0
    )
    ece = 0.0
    if conf_outcomes:
        bins = 5
        for b in range(bins):
            lo = b / bins
            hi = (b + 1) / bins
            bucket = [
                (c, y)
                for c, y in conf_outcomes
                if (lo <= c < hi) or (b == bins - 1 and abs(c - 1.0) <= 1e-12)
            ]
            if not bucket:
                continue
            avg_c = sum(c for c, _ in bucket) / len(bucket)
            avg_y = sum(y for _, y in bucket) / len(bucket)
            ece += (len(bucket) / len(conf_outcomes)) * abs(avg_y - avg_c)

    return {
        "totalResults": total_sound_results,
        "tp": tp,
        "fp": fp,
        "fn": fn,
        "precision": round(precision, 4),
        "recall": round(recall, 4),
        "f1": round(f1, 4),
        "uncertaintyExposedRate": round(uncertainty_exposed / total_sound_results, 4) if total_sound_results else 1.0,
        "lowConfidenceCount": low_conf_total,
        "lowConfidenceFlaggedRate": round(low_conf_flagged / low_conf_total, 4) if low_conf_total else 1.0,
        "brierScore": round(brier, 4),
        "expectedCalibrationError": round(ece, 4),
        "details": details,
    }
