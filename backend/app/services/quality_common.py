"""质量规则阈值、比例和检查快照共用工具。

这里不依赖 FastAPI，便于领域服务和潜在的后端单元测试直接调用。
所有比例在系统内部统一为 0~1 的小数口径：``90%``、``90``（按百分数简写）
和 ``0.90`` 都会归一化为 ``0.90``。
"""
from __future__ import annotations

from datetime import datetime, timezone
from math import isfinite
from typing import Any

RANGE_HINT = (
    "接受的数值范围：0–1 的小数（如 0.90）或 0%–100% 的百分数（如 90%），包含边界；"
    "不带 % 的 1<数值≤100 按百分数处理。阈值为空或不合法时不能判定达标。"
)

INVALID_THRESHOLD_REASON = "阈值口径为空或不合法，缺少有效阈值，不能按达标计。"


def now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def next_id(rows: list[dict[str, Any]]) -> int:
    return max((int(row.get("id", 0) or 0) for row in rows), default=0) + 1


def safe_int(value: Any, default: int = 0) -> int:
    """把表单/种子数据中的数字安全转成 int；无法解析时返回 default。"""
    if value is None:
        return default
    if isinstance(value, bool):
        return int(value)
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    text = str(value).strip().replace(",", "")
    if not text:
        return default
    try:
        return int(float(text))
    except (TypeError, ValueError, OverflowError):
        return default


def normalize_rate(
    raw: Any,
    field_name: str = "比例",
    *,
    allow_bare_large_as_percent: bool = True,
) -> tuple[float | None, str]:
    """把 0.95、95%、95 等输入归一化为 0~1 的比例。

    返回 ``(ratio, error_message)``；成功时 error 为空字符串。
    """
    if raw is None:
        return None, f"{field_name}为空：请填写 0–1 的小数或 0%–100% 的百分数。"

    if isinstance(raw, bool):
        return None, f"{field_name}不能是布尔值，请填写有效数值。"

    if isinstance(raw, (int, float)):
        try:
            number = float(raw)
        except (TypeError, ValueError, OverflowError):
            return None, f"{field_name}不合法：{raw!r}。"
        if not isfinite(number):
            return None, f"{field_name}必须是有限数值。"
        if 0 <= number <= 1:
            return number, ""
        if allow_bare_large_as_percent and 1 < number <= 100:
            return number / 100.0, ""
        return None, f"{field_name}超出范围：{raw}；有效范围为 [0, 1] 或 [0%, 100%]。"

    text = str(raw).strip()
    if not text:
        return None, f"{field_name}为空：请填写 0–1 的小数或 0%–100% 的百分数；空阈值不能按达标计。"

    normalized_text = text.replace("％", "%").replace("，", ".")
    is_percent = normalized_text.endswith("%")
    number_text = normalized_text[:-1].strip() if is_percent else normalized_text

    try:
        number = float(number_text)
    except (TypeError, ValueError):
        return None, (
            f"{field_name}不合法：原值「{text}」无法解析为数值；"
            "请使用 0.90 或 90% 形式。该记录不能按达标计。"
        )

    if not isfinite(number):
        return None, f"{field_name}必须是有限数值。"

    if is_percent:
        if not 0 <= number <= 100:
            return None, f"{field_name}超出范围：原值「{text}」；百分数必须在 0%–100% 之间。"
        return number / 100.0, ""

    if 0 <= number <= 1:
        return number, ""
    if allow_bare_large_as_percent and 1 < number <= 100:
        return number / 100.0, ""
    return None, f"{field_name}超出范围：原值「{text}」；有效范围为 0–1 或 0%–100%。"


def normalize_threshold(raw: Any) -> tuple[float | None, str]:
    """阈值归一化的语义化别名：90%、90 与 0.90 都转为 0.90。"""
    return normalize_rate(raw, "阈值口径")


def parse_threshold(raw: Any) -> float:
    """返回有效阈值；非法输入保留旧调用方可捕获的 ValueError。"""
    ratio, error = normalize_threshold(raw)
    if ratio is None:
        raise ValueError(error)
    return ratio


def format_percent(ratio: float | None, digits: int = 2) -> str:
    if ratio is None:
        return "无效"
    percent = ratio * 100
    rounded = round(percent, digits)
    if abs(rounded - round(rounded)) < 10 ** (-digits):
        return f"{int(round(rounded))}%"
    return f"{rounded:.{digits}f}".rstrip("0").rstrip(".") + "%"


def format_rate(ratio: float | None) -> str:
    if ratio is None:
        return "无效口径"
    return f"{ratio:.2f}（{format_percent(ratio)}）"


def threshold_snapshot(raw_threshold: Any) -> dict[str, Any]:
    ratio, error = normalize_rate(raw_threshold, "阈值口径")
    valid = not error and ratio is not None
    return {
        "threshold_input": "" if raw_threshold is None else raw_threshold,
        "raw_threshold": "" if raw_threshold is None else raw_threshold,
        "threshold": ratio,
        "effective_threshold": ratio,
        "threshold_ratio": ratio,
        "normalized_threshold": ratio,
        "threshold_rate": ratio,
        "effective_rate": ratio,
        "effective_threshold_text": format_rate(ratio) if valid else "无效阈值",
        "threshold_text": format_rate(ratio) if valid else "无效阈值",
        "threshold_valid": valid,
        "valid": valid,
        "threshold_error": error,
        "error": error,
        "accepted_range": RANGE_HINT,
        "range_hint": RANGE_HINT,
        "caliber": "达标率口径：实际比例 ≥ 有效阈值为未命中/达标；实际比例 < 有效阈值为命中/不达标。",
    }


def judge_rate(
    actual_raw: Any,
    threshold_raw: Any = None,
    *,
    threshold: float | None = None,
    threshold_meta: dict[str, Any] | None = None,
    field_name: str = "实际比例",
) -> dict[str, Any]:
    """按阈值口径判断一个实际比例是否命中。

    阈值或实际值无效时返回三态结果：``hit=None``、``qualified=False``。
    这样不会把“无法检查”错误地展示成达标。
    """
    snap = dict(threshold_meta) if threshold_meta is not None else threshold_snapshot(threshold_raw)
    if threshold is not None and snap.get("threshold") is None:
        snap["threshold"] = threshold
        snap["effective_threshold"] = threshold
        snap["threshold_valid"] = True
        snap["valid"] = True

    actual, actual_error = normalize_rate(actual_raw, field_name)
    base: dict[str, Any] = {
        "ok": True,
        "hit": None,
        "is_hit": None,
        "命中": None,
        "passed": False,
        "qualified": False,
        "counted_as_hit": False,
        "judgement": "检查无效/不达标（不能按达标计）",
        "valid": True,
        "value_valid": actual_error == "",
        "actual_input": "" if actual_raw is None else actual_raw,
        "value": actual,
        "actual_value": actual,
        "normalized_value": actual,
        **{k: v for k, v in snap.items() if k not in {"valid"}},
    }

    if not snap.get("threshold_valid", False) or snap.get("threshold") is None:
        reason = snap.get("threshold_error") or INVALID_THRESHOLD_REASON
        base.update({
            "ok": False,
            "hit": None,
            "passed": False,
            "qualified": False,
            "counted_as_hit": False,
            "valid": False,
            "reason": reason,
            "explanation": reason,
        })
        return base

    threshold_value = float(snap["threshold"])
    if actual_error or actual is None:
        reason = actual_error or f"{field_name}无效，不能按达标计。"
        base.update({
            "ok": False,
            "hit": None,
            "passed": False,
            "qualified": False,
            "counted_as_hit": False,
            "valid": False,
            "value_valid": False,
            "reason": reason,
            "explanation": reason,
        })
        return base

    # 给十进制换算留下极小容差，保证 90% 与 0.90 在边界上口径一致。
    hit = actual + 1e-12 < threshold_value
    if hit:
        reason = (
            f"实际比例 {actual:.2f} 小于有效阈值 {threshold_value:.2f}"
            f"（{format_percent(threshold_value)}），判定命中/不达标；"
            f"阈值原输入为「{snap.get('threshold_input')}」。"
        )
    else:
        reason = (
            f"实际比例 {actual:.2f} 大于等于有效阈值 {threshold_value:.2f}"
            f"（{format_percent(threshold_value)}），未命中，判定达标；"
            f"阈值原输入为「{snap.get('threshold_input')}」。"
        )
    base.update({
        "hit": hit,
        "is_hit": hit,
        "命中": hit,
        "passed": not hit,
        "qualified": not hit,
        "counted_as_hit": hit,
        "judgement": "命中/不达标" if hit else "未命中/达标",
        "reason": reason,
        "explanation": reason,
    })
    return base


def score_counts(total: Any, hits: Any, invalid: Any = 0) -> dict[str, Any]:
    """统一报告比例计算。

    合格率 = 明确达标行数 / 检查总行数；阈值或实际值无效的行既不算命中，
    也不能混入达标，因此必须通过 invalid_count 从合格数中扣除。
    """
    total_int = safe_int(total, 0)
    hits_int = safe_int(hits, 0)
    invalid_int = safe_int(invalid, 0)
    if total_int <= 0:
        return {
            "total": 0,
            "hits": max(0, hits_int),
            "invalid_count": max(0, invalid_int),
            "qualified_count": 0,
            "score": None,
            "score_ratio": None,
            "score_percent": None,
            "评分结果": "无法计算",
            "score_text": "无法计算（缺少有效的检查总数）",
        }
    hits_int = max(0, min(hits_int, total_int))
    invalid_int = max(0, min(invalid_int, total_int - hits_int))
    qualified_int = total_int - hits_int - invalid_int
    score = qualified_int / total_int
    percent = f"{score * 100:.2f}%"
    return {
        "total": total_int,
        "hits": hits_int,
        "hit_count": hits_int,
        "invalid_count": invalid_int,
        "qualified_count": qualified_int,
        "达标数": qualified_int,
        "score": score,
        "score_ratio": score,
        "score_decimal": f"{score:.2f}",
        "score_percent": percent,
        "评分结果": percent,
        "score_text": percent,
    }
