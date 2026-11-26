"""质量规则试检、检查轮次/批次和报告复算接口。

路由同时保留下划线模块风格和 RESTful 别名，方便既有资源页面与自动化脚本调用。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException

from app.services import service_for
from app.services.quality_result import QualityResultService
from app.services.quality_rule import QualityRuleService
from app.store import store

router = APIRouter(prefix="/api", tags=["质量治理扩展"])

rule_service: QualityRuleService = service_for("quality_rule")  # type: ignore[assignment]
result_service: QualityResultService = service_for("quality_result")  # type: ignore[assignment]


def _rule_svc() -> QualityRuleService:
    return rule_service


def _result_svc() -> QualityResultService:
    return result_service


def _first(payload: dict[str, Any], *keys: str, default: Any = None) -> Any:
    for key in keys:
        if key in payload and payload[key] is not None:
            return payload[key]
    return default


# ---- 阈值试检 ----

@router.post("/quality_rule/trial")
@router.post("/quality_rule/check-threshold")
def trial_rule_by_body(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = payload or {}
    rule_id = _first(body, "rule_id", "id", "entry_id")
    if rule_id is None:
        raise HTTPException(status_code=422, detail="缺少 rule_id")
    return trial_rule(int(rule_id), body)


trial_paths = [
    "/quality_rule/{entry_id}/trial",
    "/quality_rule/{entry_id}/test",
    "/quality_rule/{entry_id}/check",
    "/quality_rule/{entry_id}/trial-check",
    "/quality_rule/{entry_id}/trial_check",
    "/quality_rule/{entry_id}/check-threshold",
    "/quality_rule/{entry_id}/check_threshold",
    "/quality-rules/{entry_id}/trial",
    "/quality-rules/{entry_id}/test",
    "/quality-rules/{entry_id}/check",
    "/quality-rules/{entry_id}/trial-check",
    "/quality/rules/{entry_id}/trial",
    "/quality/rules/{entry_id}/check",
]


@router.post(trial_paths[0])
@router.post(trial_paths[1])
@router.post(trial_paths[2])
@router.post(trial_paths[3])
@router.post(trial_paths[4])
@router.post(trial_paths[5])
@router.post(trial_paths[6])
@router.post(trial_paths[7])
@router.post(trial_paths[8])
@router.post(trial_paths[9])
@router.post(trial_paths[10])
@router.post(trial_paths[11])
@router.post(trial_paths[12])
def trial_rule(entry_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = payload or {}
    value = _first(body, "value", "actual", "actual_value", "实际比例", "比例", "score", default="")
    record_label = str(_first(body, "record_label", "record_id", "label", "记录标识", default="试检记录"))
    persist_value = body.get("persist", body.get("save", True))
    if isinstance(persist_value, str):
        persist = persist_value.strip().lower() not in ("false", "0", "no", "off", "否")
    else:
        persist = bool(persist_value)
    threshold_override = _first(body, "threshold", "阈值口径", "effective_threshold")
    result = _rule_svc().trial_check(
        entry_id,
        value,
        record_label=record_label,
        persist=persist,
        threshold_override=threshold_override,
    )
    if result.get("message") == "质量规则不存在":
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.get("/quality_rule/{entry_id}/trial")
@router.get("/quality_rule/{entry_id}/check")
@router.get("/quality-rules/{entry_id}/trial")
def trial_rule_get(entry_id: int, value: str = "", threshold: str | None = None) -> dict[str, Any]:
    result = _rule_svc().trial_check(
        entry_id, value, persist=False, threshold_override=threshold
    )
    if result.get("message") == "质量规则不存在":
        raise HTTPException(status_code=404, detail=result["message"])
    return result


@router.get("/quality-runs")
def list_runs() -> dict[str, Any]:
    rows = list(store.rows("quality_check_run"))
    return {"items": rows, "total": len(rows)}


@router.get("/quality-batches")
def list_batches() -> dict[str, Any]:
    rows = list(store.rows("quality_check_batch"))
    return {"items": rows, "total": len(rows)}


# ---- 检查批次 ----

batch_create_paths = [
    "/quality_rule/{entry_id}/batches",
    "/quality_rule/{entry_id}/check-batch",
    "/quality_rule/{entry_id}/check-batches",
    "/quality-rules/{entry_id}/batches",
]


@router.post(batch_create_paths[0])
@router.post(batch_create_paths[1])
@router.post(batch_create_paths[2])
@router.post(batch_create_paths[3])
def create_rule_batch(entry_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    result = _rule_svc().create_check_batch(entry_id, payload or {})
    if not result.get("ok") and result.get("message") == "质量规则不存在":
        raise HTTPException(status_code=404, detail=result["message"])
    return result


batch_get_paths = [
    "/quality-batches/{batch_id}",
    "/quality_batch/{batch_id}",
    "/quality_check_batch/{batch_id}",
    "/quality_check_batches/{batch_id}",
    "/check-batches/{batch_id}",
]


@router.get(batch_get_paths[0])
@router.get(batch_get_paths[1])
@router.get(batch_get_paths[2])
@router.get(batch_get_paths[3])
@router.get(batch_get_paths[4])
def get_batch(batch_id: int) -> dict[str, Any]:
    batch = _rule_svc().get_batch(batch_id)
    if batch is None:
        raise HTTPException(status_code=404, detail=f"检查批次 {batch_id} 不存在")
    return batch


# ---- 执行轮次 ----

run_start_paths = [
    "/quality_rule/{entry_id}/runs",
    "/quality_rule/{entry_id}/run",
    "/quality_rule/{entry_id}/execute",
    "/quality-rules/{entry_id}/runs",
    "/quality-rules/{entry_id}/execute",
]


@router.post(run_start_paths[0])
@router.post(run_start_paths[1])
@router.post(run_start_paths[2])
@router.post(run_start_paths[3])
@router.post(run_start_paths[4])
def start_run(entry_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    result = _rule_svc().start_check_run(entry_id, payload or {})
    if isinstance(result, dict) and result.get("message") == "质量规则不存在":
        raise HTTPException(status_code=404, detail=result["message"])
    return result


run_get_paths = [
    "/quality-runs/{run_id}",
    "/quality_run/{run_id}",
    "/quality_check_run/{run_id}",
    "/quality_check_runs/{run_id}",
    "/check-runs/{run_id}",
]


@router.get(run_get_paths[0])
@router.get(run_get_paths[1])
@router.get(run_get_paths[2])
@router.get(run_get_paths[3])
@router.get(run_get_paths[4])
def get_run(run_id: int) -> dict[str, Any]:
    run = _rule_svc().get_run(run_id)
    if run is None:
        raise HTTPException(status_code=404, detail=f"检查轮次 {run_id} 不存在")
    return run


run_continue_paths = [
    "/quality-runs/{run_id}/batches",
    "/quality-runs/{run_id}/continue",
    "/quality_check_run/{run_id}/continue",
    "/quality_check_runs/{run_id}/batches",
]


@router.post(run_continue_paths[0])
@router.post(run_continue_paths[1])
@router.post(run_continue_paths[2])
@router.post(run_continue_paths[3])
def continue_run(run_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = payload or {}
    if body.get("complete") is True and not _rule_svc().get_run(run_id):
        raise HTTPException(status_code=404, detail=f"检查轮次 {run_id} 不存在")
    result = _rule_svc().add_run_batch(run_id, body)
    if not result.get("ok"):
        if "不存在" in str(result.get("message", "")):
            raise HTTPException(status_code=404, detail=result["message"])
        return result
    if body.get("complete") is True:
        completed = _rule_svc().complete_run(run_id)
        return completed
    return result


run_complete_paths = [
    "/quality-runs/{run_id}/complete",
    "/quality_check_run/{run_id}/complete",
]


@router.post(run_complete_paths[0])
@router.post(run_complete_paths[1])
def complete_run(run_id: int) -> dict[str, Any]:
    result = _rule_svc().complete_run(run_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message"))
    return result


# ---- 质量报告详情、复算和生成 ----

report_detail_paths = [
    "/quality_result/{entry_id}/detail",
    "/quality-results/{entry_id}",
    "/quality-results/{entry_id}/detail",
    "/quality-reports/{entry_id}",
    "/quality-reports/{entry_id}/detail",
]


@router.get(report_detail_paths[0])
@router.get(report_detail_paths[1])
@router.get(report_detail_paths[2])
@router.get(report_detail_paths[3])
@router.get(report_detail_paths[4])
def report_detail(entry_id: int) -> dict[str, Any]:
    detail = _result_svc().get_report_detail(entry_id)
    if detail is None:
        raise HTTPException(status_code=404, detail=f"质量报告 {entry_id} 不存在")
    return detail


report_recompute_paths = [
    "/quality_result/{entry_id}/recompute",
    "/quality_result/{entry_id}/recalculate",
    "/quality-results/{entry_id}/recompute",
    "/quality-reports/{entry_id}/recompute",
]


@router.post(report_recompute_paths[0])
@router.post(report_recompute_paths[1])
@router.post(report_recompute_paths[2])
@router.post(report_recompute_paths[3])
def recompute_report(entry_id: int) -> dict[str, Any]:
    result = _result_svc().recompute_report(entry_id)
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message"))
    return result


@router.post("/quality_result/generate")
@router.post("/quality-results/generate")
@router.post("/quality-reports/generate")
def generate_smart_report(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = payload or {}
    run_id = _first(body, "run_id", "execution_round", "执行轮次ID")
    batch_id = _first(body, "batch_id", "check_batch_id")
    report_id = _first(body, "report_id", "id")
    if run_id is not None:
        return report_from_run(body)
    if batch_id is not None:
        return report_from_batch(body)
    if report_id is not None:
        result = _result_svc().generate_report(int(report_id))
        if not result.get("ok"):
            raise HTTPException(status_code=422, detail=result.get("message"))
        return {"ok": True, "report_id": int(report_id), "report": _result_svc().get_report_detail(int(report_id)), **result}
    raise HTTPException(status_code=422, detail="缺少 run_id、batch_id 或 report_id")


@router.post("/quality_result/from-batch")
@router.post("/quality-results/from-batch")
def report_from_batch(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = payload or {}
    batch_id = _first(body, "batch_id", "check_batch_id", "id")
    if batch_id is None:
        raise HTTPException(status_code=422, detail="缺少 batch_id")
    result = _result_svc().create_report_from_batch(int(batch_id))
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message"))
    return result


run_report_paths = [
    "/quality_result/from-run",
    "/quality_result/from_run",
    "/quality_result/generate-from-run",
    "/quality_result/generate_from_run",
    "/quality-results/from-run",
    "/quality-reports/from-run",
]


@router.post(run_report_paths[0])
@router.post(run_report_paths[1])
@router.post(run_report_paths[2])
@router.post(run_report_paths[3])
@router.post(run_report_paths[4])
@router.post(run_report_paths[5])
def report_from_run(payload: dict[str, Any] | None = None) -> dict[str, Any]:
    body = payload or {}
    run_id = _first(body, "run_id", "execution_round", "执行轮次ID", "id")
    if run_id is None:
        raise HTTPException(status_code=422, detail="缺少 run_id")
    result = _result_svc().create_report_from_run(
        int(run_id), create_batch_reports=bool(body.get("create_batch_reports", False))
    )
    if not result.get("ok"):
        raise HTTPException(status_code=404, detail=result.get("message"))
    return result
