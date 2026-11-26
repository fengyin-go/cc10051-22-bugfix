"""质量规则库领域服务：管理质量规则、阈值口径、试检和不可变检查批次。

关键约束：
* ``90%`` 与 ``0.90`` 必须归一化为同一个 0~1 比例；
* 空/非法阈值给出解释且 ``qualified=False``，不能按达标处理；
* 每次试检/批量检查都保存当时阈值快照和逐行理由，报告只归并真实输出。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.quality_common import (
    RANGE_HINT,
    format_rate,
    judge_rate,
    next_id,
    now_iso,
    safe_int,
    score_counts,
    threshold_snapshot,
)
from app.store import store


class QualityRuleService(BaseModuleService):
    MODULE = "quality_rule"
    ENTITY = "质量规则"
    OPERATION_TERM = "校验"
    LIST_FIELDS = ["规则名称", "实体编码", "检查维度", "阈值口径", "严重级别"]
    REQUIRED_FIELDS = ["规则名称", "实体编码", "检查维度"]
    STATUS_ORDER = ["草稿", "已启用", "已停用"]
    ACTION_RULES = {"启用规则": "已启用", "停用规则": "已停用"}
    NEGATIVE_ACTIONS = ["停用规则"]

    # ---- 阈值录入与展示 ----

    def normalize_threshold(self, raw: Any) -> dict[str, Any]:
        """供接口/单元测试直接调用的阈值归一化入口。"""
        return threshold_snapshot(raw)

    def validate_threshold(self, raw: Any) -> tuple[bool, str, float | None]:
        snap = threshold_snapshot(raw)
        return bool(snap.get("threshold_valid")), str(snap.get("threshold_error") or ""), snap.get("threshold")

    def decorate_rule(self, entry: dict[str, Any] | None) -> dict[str, Any] | None:
        """补齐规则的原输入、有效阈值、校验解释和阈值版本。"""
        if entry is None:
            return None
        raw = entry.get("阈值口径", "")
        snap = threshold_snapshot(raw)
        entry["阈值原值"] = snap["threshold_input"]
        entry["原输入"] = snap["threshold_input"]
        entry["原始阈值输入"] = snap["threshold_input"]
        entry["有效阈值"] = snap["effective_threshold_text"]
        entry["有效阈值口径"] = snap["effective_threshold_text"]
        entry["effective_threshold_text"] = snap["effective_threshold_text"]
        entry["effective_threshold"] = snap["effective_threshold"]
        entry["threshold"] = snap["threshold"]
        entry["threshold_value"] = snap["threshold"]
        entry["threshold_valid"] = snap["threshold_valid"]
        entry["阈值合法"] = snap["threshold_valid"]
        entry["threshold_error"] = snap["threshold_error"]
        entry["阈值校验说明"] = snap["threshold_error"] or "阈值合法，90% 与 0.90 使用同一比例口径。"
        entry["accepted_range"] = RANGE_HINT
        entry["数值范围说明"] = RANGE_HINT
        entry.setdefault("阈值版本历史", [])
        if not entry["阈值版本历史"]:
            entry["阈值版本历史"].append({
                "version": 1,
                "raw_threshold": snap["threshold_input"],
                "threshold": snap["threshold"],
                "effective_threshold_text": snap["effective_threshold_text"],
                "threshold_valid": snap["threshold_valid"],
                "changed_at": entry.get("created_at") or now_iso(),
                "change_reason": "初始阈值口径",
            })
            entry["当前阈值版本"] = 1
        else:
            entry.setdefault("当前阈值版本", len(entry["阈值版本历史"]))
        return entry

    # 兼容旧命名。
    _decorate_rule = decorate_rule

    def list_entries(self, **kwargs: Any) -> tuple[list[dict[str, Any]], int]:
        rows, total = super().list_entries(**kwargs)
        for row in rows:
            self.decorate_rule(row)
        return rows, total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        return self.decorate_rule(store.find(self.MODULE, entry_id))

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is None:
            return None, missing
        entry.setdefault("今日命中", "0")
        entry["created_at"] = now_iso()
        self.decorate_rule(entry)
        return entry, missing

    def update_entry(
        self, entry_id: int, values: dict[str, Any]
    ) -> tuple[dict[str, Any] | None, list[str]]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, [f"{self.ENTITY} {entry_id} 不存在或已归档"]

        old_raw = entry.get("阈值口径", "")
        for field in self.LIST_FIELDS:
            if field in values:
                entry[field] = values.get(field)
        if "今日命中" in values:
            entry["今日命中"] = values.get("今日命中")

        new_raw = entry.get("阈值口径", "")
        self.decorate_rule(entry)
        errors: list[str] = []
        history = entry["阈值版本历史"]
        latest_raw = history[-1].get("raw_threshold") if history else None
        if str(old_raw) != str(new_raw) or latest_raw != new_raw:
            version = safe_int(entry.get("当前阈值版本"), len(history)) + 1
            history.append({
                "version": version,
                "raw_threshold": new_raw,
                "threshold": entry.get("effective_threshold"),
                "effective_threshold_text": entry.get("effective_threshold_text"),
                "threshold_valid": bool(entry.get("threshold_valid")),
                "changed_at": now_iso(),
                "change_reason": values.get("change_reason") or values.get("修订原因") or "编辑阈值口径",
            })
            entry["当前阈值版本"] = version

        if not entry.get("threshold_valid", False):
            errors.append(str(entry.get("threshold_error") or "阈值口径不合法"))
        return entry, errors

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return None, f"{self.ENTITY} {entry_id} 不存在或已归档"
        self.decorate_rule(entry)
        if action == "启用规则" and not entry.get("threshold_valid", False):
            return None, (
                f"规则不能启用：{entry.get('threshold_error')} "
                "请先修正阈值；无效口径不会按达标处理。"
            )
        result, message = super().run_action(entry_id, action)
        return self.decorate_rule(result), message

    # ---- 阈值试检 ----

    def check_threshold(self, entry_id: int, value: Any) -> dict[str, Any]:
        """按当前规则阈值判定单个比例。

        保留旧方法名和 ``hit/threshold`` 返回键；同时补充三态校验和解释。
        """
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"ok": False, "message": "质量规则不存在", "qualified": False}
        self.decorate_rule(entry)
        result = judge_rate(
            value,
            threshold_meta=threshold_snapshot(entry.get("阈值口径", "")),
        )
        result.update({
            "rule_id": entry_id,
            "规则名称": entry.get("规则名称", ""),
            "severity": entry.get("严重级别", "中"),
            "严重级别": entry.get("严重级别", "中"),
        })
        if result.get("hit") is True:
            entry["今日命中"] = str(safe_int(entry.get("今日命中"), 0) + 1)
        result["hit_count"] = 1 if result.get("hit") is True else 0
        result["invalid_count"] = 1 if result.get("hit") is None else 0
        return result

    def trial_check(
        self,
        entry_id: int,
        actual_value: Any,
        *,
        record_label: str = "试检记录",
        persist: bool = True,
        threshold_override: Any = None,
    ) -> dict[str, Any]:
        """试检同一条记录，并默认保存为可复查的单条检查批次。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"ok": False, "message": "质量规则不存在"}
        self.decorate_rule(entry)
        if not persist:
            override = threshold_override
            snap = threshold_snapshot(entry.get("阈值口径", "")) if override is None else threshold_snapshot(override)
            result = judge_rate(actual_value, threshold_meta=snap)
            result.update({
                "ok": bool(result.get("ok")),
                "rule_id": entry_id,
                "规则名称": entry.get("规则名称", ""),
                "severity": entry.get("严重级别", "中"),
            })
            return result

        payload: dict[str, Any] = {
            "source": "trial",
            "record_label": record_label,
            "values": [actual_value],
            "persist": persist,
        }
        if threshold_override is not None:
            payload["threshold"] = threshold_override
        batch_result = self.create_check_batch(entry_id, payload, source="trial")
        if not batch_result.get("ok"):
            return batch_result
        item = (batch_result.get("items") or [None])[0]
        item_valid = bool(item and item.get("valid", False))
        return {
            "ok": item_valid,
            "message": "试检完成，结果和阈值快照已保存到检查批次" if item_valid else (item or {}).get("reason", "阈值或实际值不合法，不能按达标计"),
            "trial": item,
            "item": item,
            "batch": batch_result.get("batch"),
            "batch_id": batch_result.get("batch_id"),
            "check_batch_id": batch_result.get("batch_id"),
            "check_batch_no": batch_result.get("batch_no"),
            "hit_count": 1 if item and item.get("hit") is True else 0,
            "invalid_count": 1 if item and item.get("hit") is None else 0,
            **(item or {}),
        }

    # ---- 真实检查批次/执行轮 ----

    def _extract_outputs(self, payload: dict[str, Any] | None) -> list[dict[str, Any]]:
        payload = payload or {}
        raw_collection = (
            payload.get("items")
            if payload.get("items") is not None
            else payload.get("values")
            if payload.get("values") is not None
            else payload.get("rows")
            if payload.get("rows") is not None
            else None
        )
        if raw_collection is None:
            if any(key in payload for key in ("value", "actual", "实际比例", "比例", "score")):
                raw_collection = [payload]
            else:
                raw_collection = []

        outputs: list[dict[str, Any]] = []
        for index, raw in enumerate(raw_collection, start=1):
            if isinstance(raw, dict):
                label = (
                    raw.get("记录标识")
                    or raw.get("record_label")
                    or raw.get("record_id")
                    or raw.get("id")
                    or raw.get("label")
                    or raw.get("name")
                    or raw.get("记录编号")
                    or f"记录-{index}"
                )
                actual = None
                for key in ("实际比例", "actual_value", "value", "ratio", "比例", "得分", "score"):
                    if key in raw:
                        actual = raw.get(key)
                        break
                outputs.append({"record_label": str(label), "actual": actual})
            else:
                outputs.append({"record_label": f"记录-{index}", "actual": raw})
        return outputs

    def create_check_batch(
        self,
        entry_id: int,
        payload: dict[str, Any] | None = None,
        *,
        run_id: int | None = None,
        source: str = "manual",
    ) -> dict[str, Any]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"ok": False, "message": "质量规则不存在", "items": []}
        self.decorate_rule(entry)
        payload = payload or {}
        outputs = self._extract_outputs(payload)

        override = payload.get("threshold", payload.get("阈值口径"))
        if override is not None and str(override) != "":
            snap = threshold_snapshot(override)
            threshold_source = "request_override"
        else:
            snap = threshold_snapshot(entry.get("阈值口径", ""))
            threshold_source = f"rule_version_{entry.get('当前阈值版本', 1)}"

        batches = store.rows("quality_check_batch")
        batch_id = next_id(batches)
        batch_no = f"QCHK-B-{batch_id:04d}"
        now = now_iso()
        run_row = store.find("quality_check_run", run_id) if run_id is not None else None
        if run_row is not None:
            run_id = int(run_row["id"])
            run_no = run_row.get("run_no") or f"QCHK-R-{run_id:04d}"
        else:
            run_no = payload.get("run_no")

        batch: dict[str, Any] = {
            "id": batch_id,
            "batch_id": batch_id,
            "check_batch_id": batch_id,
            "批次编号": batch_no,
            "batch_no": batch_no,
            "check_batch_no": batch_no,
            "run_id": run_id,
            "run_no": run_no,
            "执行轮次": run_no,
            "rule_id": entry_id,
            "规则ID": entry_id,
            "规则名称": entry.get("规则名称", ""),
            "实体编码": entry.get("实体编码", ""),
            "rule_version": entry.get("当前阈值版本", 1),
            "threshold_source": threshold_source,
            "阈值口径": snap.get("threshold_input"),
            "threshold_input": snap.get("threshold_input"),
            "raw_threshold": snap.get("threshold_input"),
            "有效阈值": snap.get("effective_threshold_text"),
            "effective_threshold": snap.get("effective_threshold"),
            "threshold": snap.get("threshold"),
            "threshold_valid": snap.get("threshold_valid"),
            "threshold_error": snap.get("threshold_error"),
            "threshold_snapshot": snap,
            "accepted_range": RANGE_HINT,
            "source": payload.get("source", source),
            "status": "已检查",
            "created_at": now,
            "checked_at": now,
            "total": len(outputs),
            "checked_count": len(outputs),
            "hit_count": 0,
            "命中数": 0,
            "invalid_count": 0,
            "items": [],
        }
        batches.append(batch)

        items_table = store.rows("quality_check_item")
        created_items: list[dict[str, Any]] = []
        hit_count = 0
        invalid_count = 0
        for output in outputs:
            judged = judge_rate(output["actual"], threshold_meta=snap)
            item_id = next_id(items_table)
            item_no = f"QCHK-I-{item_id:05d}"
            item: dict[str, Any] = {
                "id": item_id,
                "item_id": item_id,
                "item_no": item_no,
                "明细编号": item_no,
                "batch_id": batch_id,
                "check_batch_id": batch_id,
                "batch_no": batch_no,
                "check_batch_no": batch_no,
                "run_id": run_id,
                "rule_id": entry_id,
                "rule_version": entry.get("当前阈值版本", 1),
                "记录标识": output["record_label"],
                "record_label": output["record_label"],
                "实际比例输入": judged.get("actual_input"),
                "actual_input": judged.get("actual_input"),
                "实际比例": judged.get("actual_value"),
                "actual_value": judged.get("actual_value"),
                "value": judged.get("value"),
                "阈值口径": snap.get("threshold_input"),
                "threshold_input": snap.get("threshold_input"),
                "adopted_threshold": snap.get("threshold"),
                "threshold": snap.get("threshold"),
                "normalized_threshold": snap.get("normalized_threshold") or snap.get("threshold"),
                "effective_threshold": snap.get("threshold"),
                "有效阈值": snap.get("effective_threshold_text"),
                "threshold_version": entry.get("当前阈值版本", 1),
                "threshold_source": threshold_source,
                "hit": judged.get("hit"),
                "is_hit": judged.get("is_hit"),
                "命中": judged.get("hit"),
                "原始命中": judged.get("hit"),
                "passed": judged.get("passed"),
                "qualified": judged.get("qualified"),
                "judgement": judged.get("judgement"),
                "valid": judged.get("valid"),
                "counted_as_hit": judged.get("counted_as_hit", False),
                "reason": judged.get("reason"),
                "判定说明": judged.get("reason"),
                "original_reason": judged.get("reason"),
                "原始判定理由": judged.get("reason"),
                "created_at": now,
                "checked_at": now,
                "revision_history": [],
            }
            items_table.append(item)
            created_items.append(item)
            batch["items"].append(item_id)
            if item["hit"] is True:
                hit_count += 1
            elif item["hit"] is None or not item.get("valid", True):
                invalid_count += 1

        batch["hit_count"] = hit_count
        batch["命中数"] = hit_count
        batch["invalid_count"] = invalid_count
        batch["score"] = score_counts(len(outputs), hit_count, invalid_count)

        entry["今日命中"] = str(safe_int(entry.get("今日命中"), 0) + hit_count)

        if run_row is not None:
            batch_ids = run_row.setdefault("batch_ids", [])
            if batch_id not in batch_ids:
                batch_ids.append(batch_id)
            self.refresh_run(run_id)

        return {
            "ok": True,
            "message": f"已保存检查批次 {batch_no}",
            "batch_id": batch_id,
            "check_batch_id": batch_id,
            "batch_no": batch_no,
            "check_batch_no": batch_no,
            "batch": self.get_batch(batch_id),
            "items": created_items,
            "hit_count": hit_count,
            "invalid_count": invalid_count,
            "total": len(outputs),
        }

    def get_batch(self, batch_id: int) -> dict[str, Any] | None:
        batch = store.find("quality_check_batch", batch_id)
        if batch is None:
            return None
        result = dict(batch)
        batch_no = result.get("batch_no") or result.get("check_batch_no") or result.get("批次编号")
        result["batch_no"] = batch_no
        result["check_batch_no"] = result.get("check_batch_no") or batch_no
        result["批次编号"] = result.get("批次编号") or batch_no
        result["items"] = [
            item for item in store.rows("quality_check_item")
            if safe_int(item.get("batch_id")) == batch_id
        ]
        result["score_detail"] = score_counts(batch.get("total"), batch.get("hit_count"))
        return result

    def start_check_run(
        self, entry_id: int, payload: dict[str, Any] | None = None
    ) -> dict[str, Any]:
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"ok": False, "message": "质量规则不存在"}
        self.decorate_rule(entry)
        payload = payload or {}
        runs = store.rows("quality_check_run")
        run_id = next_id(runs)
        run_no = f"QCHK-R-{run_id:04d}"
        run: dict[str, Any] = {
            "id": run_id,
            "run_id": run_id,
            "execution_round": run_id,
            "执行轮次ID": run_id,
            "run_no": run_no,
            "执行轮次": run_no,
            "rule_id": entry_id,
            "规则ID": entry_id,
            "规则名称": entry.get("规则名称", ""),
            "实体编码": entry.get("实体编码", ""),
            "status": "检查中",
            "run_status": "检查中",
            "started_at": now_iso(),
            "created_at": now_iso(),
            "finished_at": None,
            "batch_ids": [],
            "report_ids": [],
            "total": 0,
            "checked_count": 0,
            "hit_count": 0,
            "invalid_count": 0,
        }
        runs.append(run)

        response: dict[str, Any] = {
            "ok": True,
            "message": f"执行轮 {run_no} 已创建",
            "run": self.get_run(run_id),
            "run_id": run_id,
            "id": run_id,
            "run_no": run_no,
        }
        if self._extract_outputs(payload):
            batch_result = self.create_check_batch(
                entry_id, payload, run_id=run_id, source=payload.get("source", "run_first_half")
            )
            response["batch"] = batch_result.get("batch")
            response["batch_id"] = batch_result.get("batch_id")
            if payload.get("complete"):
                completed = self.complete_run(run_id)
                completed["run"] = self.get_run(run_id)
                return completed
        detail = self.get_run(run_id)
        if detail is not None:
            response["run"] = detail
            response.update({k: v for k, v in detail.items() if k not in response})
        return response

    def add_run_batch(self, run_id: int, payload: dict[str, Any] | None = None) -> dict[str, Any]:
        run = store.find("quality_check_run", run_id)
        if run is None:
            return {"ok": False, "message": f"检查轮次 {run_id} 不存在"}
        if run.get("status") == "已完成" and not (payload or {}).get("reopen"):
            return {"ok": False, "message": "检查轮次已完成，不能继续追加批次；可显式 reopen 后复查。"}
        if run.get("status") != "检查中":
            run["status"] = "检查中"
        result = self.create_check_batch(
            safe_int(run.get("rule_id")),
            payload or {},
            run_id=run_id,
            source=(payload or {}).get("source", "run_continue"),
        )
        if not result.get("ok"):
            return result
        if (payload or {}).get("complete"):
            completed = self.complete_run(run_id)
            result["run"] = completed
        else:
            result["run"] = self.get_run(run_id)
        return result

    def refresh_run(self, run_id: int) -> dict[str, Any] | None:
        run = store.find("quality_check_run", run_id)
        if run is None:
            return None
        batches = [
            batch for batch in store.rows("quality_check_batch")
            if safe_int(batch.get("run_id")) == run_id
        ]
        items = [
            item for item in store.rows("quality_check_item")
            if safe_int(item.get("run_id")) == run_id
        ]
        run["batch_ids"] = [b.get("id") for b in batches]
        run["total"] = len(items)
        run["checked_count"] = len(items)
        run["hit_count"] = sum(1 for item in items if item.get("hit") is True)
        run["命中数"] = run["hit_count"]
        run["invalid_count"] = sum(1 for item in items if item.get("hit") is None)
        thresholds = {
            (
                str(batch.get("threshold_input", "")),
                batch.get("effective_threshold"),
                batch.get("rule_version"),
            )
            for batch in batches
        }
        run["threshold_count"] = len(thresholds)
        run["mixed_threshold"] = len(thresholds) > 1
        run["口径一致"] = len(thresholds) <= 1
        run["score_detail"] = score_counts(len(items), run["hit_count"], run["invalid_count"])
        return run

    def complete_run(self, run_id: int) -> dict[str, Any]:
        run = self.refresh_run(run_id)
        if run is None:
            return {"ok": False, "message": f"检查轮次 {run_id} 不存在"}
        run["status"] = "已完成"
        run["run_status"] = "已完成"
        run["finished_at"] = now_iso()
        detail = self.get_run(run_id)
        return {"ok": True, "message": f"执行轮次 {run.get('run_no')} 已完成", "run": detail, **detail}

    def get_run(self, run_id: int) -> dict[str, Any] | None:
        run = self.refresh_run(run_id)
        if run is None:
            return None
        result = dict(run)
        result["run_no"] = run.get("run_no")
        result["batches"] = [
            self.get_batch(safe_int(batch_id))
            for batch_id in run.get("batch_ids", [])
            if self.get_batch(safe_int(batch_id)) is not None
        ]
        result["items"] = [
            item for item in store.rows("quality_check_item")
            if safe_int(item.get("run_id")) == run_id
        ]
        result["caliber_groups"] = self._caliber_groups(result["batches"], result["items"])
        return result

    def _caliber_groups(
        self, batches: list[dict[str, Any]], items: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        groups: dict[str, dict[str, Any]] = {}
        for batch in batches:
            key = "|".join([
                str(batch.get("threshold_input", "")),
                str(batch.get("effective_threshold", "")),
                str(batch.get("rule_version", "")),
            ])
            group = groups.setdefault(key, {
                "key": key,
                "rule_version": batch.get("rule_version"),
                "threshold_input": batch.get("threshold_input"),
                "阈值口径": batch.get("threshold_input"),
                "effective_threshold": batch.get("effective_threshold"),
                "有效阈值": batch.get("有效阈值"),
                "batch_ids": [],
                "batch_nos": [],
                "items": [],
                "total": 0,
                "hits": 0,
                "invalid_count": 0,
            })
            group["batch_ids"].append(batch.get("id"))
            group["batch_nos"].append(batch.get("batch_no"))
        for item in items:
            key = "|".join([
                str(item.get("threshold_input", item.get("阈值口径", ""))),
                str(item.get("effective_threshold", item.get("adopted_threshold", ""))),
                str(item.get("rule_version", "")),
            ])
            # 若历史明细缺少版本分组，则归入唯一/未知组。
            if key not in groups and len(groups) == 1:
                key = next(iter(groups))
            group = groups.get(key)
            if group is None:
                group = groups.setdefault(key, {
                    "key": key,
                    "rule_version": item.get("rule_version"),
                    "threshold_input": item.get("threshold_input"),
                    "阈值口径": item.get("threshold_input"),
                    "effective_threshold": item.get("effective_threshold"),
                    "有效阈值": format_rate(item.get("effective_threshold")),
                    "batch_ids": [],
                    "batch_nos": [item.get("batch_no")],
                    "items": [],
                    "total": 0,
                    "hits": 0,
                    "invalid_count": 0,
                })
            group["items"].append(item)
            group["total"] += 1
            if item.get("hit") is True:
                group["hits"] += 1
            elif item.get("hit") is None:
                group["invalid_count"] += 1
        for group in groups.values():
            group["score_detail"] = score_counts(group["total"], group["hits"], group["invalid_count"])
        return list(groups.values())

    # ---- 旧版批量/派发兼容入口 ----

    def run_rule_batch(self, entry_id: int, rows: list[dict[str, Any]]) -> dict[str, Any]:
        """批量执行原有“检查维度字段非空”规则，输出命中的记录集合。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None or entry.get("status") != "已启用":
            return {"ok": False, "message": "规则未启用", "hits": []}
        self.decorate_rule(entry)
        dimension = str(entry.get("检查维度", ""))
        hits = [r for r in rows if not str(r.get(dimension, "")).strip()]
        entry["今日命中"] = str(safe_int(entry.get("今日命中"), 0) + len(hits))
        return {
            "ok": True,
            "hits": hits,
            "checked": len(rows),
            "dimension": dimension,
            "threshold_snapshot": threshold_snapshot(entry.get("阈值口径")),
        }

    def dispatch_result_report(self, entry_id: int, hit_count: int, total: int) -> int:
        """派发质量报告生成任务到 quality_result 模块。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return 0
        self.decorate_rule(entry)
        results = store.rows("quality_result")
        report_id = next_id(results)
        score = score_counts(total, hit_count)
        results.append({
            "id": report_id,
            "报告批次": f"qr-{entry.get('规则名称')}-{report_id}",
            "实体编码": entry.get("实体编码", ""),
            "检查总数": str(total),
            "命中数": str(hit_count),
            "评分结果": score["评分结果"],
            "score_ratio": score["score_ratio"],
            "score_decimal": score.get("score_decimal"),
            "score_percent": score["score_percent"],
            "rule_id": entry_id,
            "阈值口径": entry.get("阈值口径", ""),
            "有效阈值": entry.get("有效阈值", ""),
            "effective_threshold": entry.get("effective_threshold"),
            "threshold_snapshot": threshold_snapshot(entry.get("阈值口径")),
            "data_source": "manual_count",
            "reproducible": False,
            "status": "已生成",
            "pending": False,
            "abnormal": hit_count > 0,
            "created_at": now_iso(),
        })
        return report_id

    def consume_cleanse_output(self, entry_id: int) -> list[str]:
        """读取清洗模块输出的数据集作为检查输入。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return []
        return [r.get("规则名称", "") for r in store.rows("std_cleanse")
                if r.get("实体编码") == entry.get("实体编码") and r.get("status") == "已启用"]

    def disable_with_reason(self, entry_id: int, reason: str) -> str:
        """停用规则并登记停用原因，防止误启用。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return "质量规则不存在"
        entry["status"] = "已停用"
        entry["abnormal"] = True
        entry["停用原因"] = reason
        return f"规则 {entry.get('规则名称')} 已停用: {reason}"

    def align_severity_order(self, entry_id: int, min_severity: str) -> bool:
        """校准严重级别顺序，确保告警口径统一。"""
        order = {"低": 0, "中": 1, "高": 2}
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return False
        current = str(entry.get("严重级别", "中"))
        if order.get(current, 1) < order.get(min_severity, 1):
            entry["严重级别"] = min_severity
            return True
        return False
