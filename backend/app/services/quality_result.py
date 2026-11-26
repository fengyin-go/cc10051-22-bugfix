"""质量报告领域服务：按执行轮/检查批次归并真实规则输出。

报告保存阈值快照与逐行判定理由；规则后续修改不会改写历史批次。
“重算”只使用明细中保存的当时阈值，并保留原始命中标记和理由。
"""
from __future__ import annotations

from typing import Any

from app.services.base import BaseModuleService
from app.services.quality_common import (
    format_rate,
    judge_rate,
    next_id,
    normalize_rate,
    now_iso,
    safe_int,
    score_counts,
    threshold_snapshot,
)
from app.services.quality_rule import QualityRuleService
from app.store import store

quality_rule_service = QualityRuleService()


class QualityResultService(BaseModuleService):
    MODULE = "quality_result"
    ENTITY = "质量结果"
    OPERATION_TERM = "校验"
    LIST_FIELDS = ["报告批次", "实体编码", "检查总数", "命中数", "评分结果"]
    REQUIRED_FIELDS = ["报告批次", "实体编码", "检查总数"]
    STATUS_ORDER = ["生成中", "已生成", "生成失败"]
    ACTION_RULES = {"生成报告": "已生成", "重试生成": "已生成"}
    NEGATIVE_ACTIONS = []

    # ---- 报告装配 ----

    def decorate_report(self, entry: dict[str, Any] | None) -> dict[str, Any] | None:
        if entry is None:
            return None
        raw_threshold = entry.get("阈值口径", entry.get("threshold_input", ""))
        if raw_threshold or entry.get("effective_threshold") is not None:
            snap = threshold_snapshot(raw_threshold)
            if snap.get("threshold") is None and entry.get("effective_threshold") is not None:
                try:
                    snap["threshold"] = float(entry["effective_threshold"])
                    snap["effective_threshold"] = snap["threshold"]
                    snap["threshold_valid"] = True
                    snap["valid"] = True
                    snap["effective_threshold_text"] = format_rate(snap["threshold"])
                except (TypeError, ValueError):
                    pass
            entry["threshold_snapshot"] = snap
            entry["原输入"] = snap.get("threshold_input", raw_threshold)
            entry["有效阈值"] = entry.get("有效阈值") or snap.get("effective_threshold_text")
            entry["effective_threshold"] = snap.get("effective_threshold")
            entry["threshold_valid"] = snap.get("threshold_valid")
        entry.setdefault("reproducible", bool(entry.get("batch_id") or entry.get("run_id")))
        entry.setdefault("confirmed", entry.get("status") == "已生成")
        entry.setdefault("确认状态", "已确认" if entry.get("status") == "已生成" else "未确认")
        return entry

    def list_entries(self, **kwargs: Any) -> tuple[list[dict[str, Any]], int]:
        rows, total = super().list_entries(**kwargs)
        for row in rows:
            self.decorate_report(row)
        return rows, total

    def get_entry(self, entry_id: int) -> dict[str, Any] | None:
        # 通用 GET /api/quality_result/{id} 也直接返回关联批次和逐行输出。
        return self.get_report_detail(entry_id)

    def create_entry(self, values: dict[str, Any]) -> tuple[dict[str, Any] | None, list[str]]:
        entry, missing = super().create_entry(values)
        if entry is not None:
            # 允许调用方在通用登记接口里直接绑定已存在的执行轮/批次。
            for key in (
                "rule_id", "run_id", "batch_id", "check_batch_id", "run_no",
                "执行轮次", "check_batch_no", "检查批次", "check_batch_ids",
                "阈值口径", "threshold_input", "有效阈值", "effective_threshold",
            ):
                if key in values:
                    entry[key] = values[key]
            self.decorate_report(entry)
        return entry, missing

    def _get_report_row(self, entry_id: int) -> dict[str, Any] | None:
        return self.decorate_report(store.find(self.MODULE, entry_id))

    def _items_for_scope(self, report: dict[str, Any]) -> list[dict[str, Any]]:
        run_id = report.get("run_id")
        batch_id = report.get("batch_id") or report.get("check_batch_id")
        item_ids = report.get("check_item_ids") or []
        items: list[dict[str, Any]] = []
        if batch_id is not None and batch_id != "":
            # 批次报告必须严格限定本批次；即使批次属于某个执行轮，也不能扩大到整轮。
            batch_id = safe_int(batch_id)
            items = [
                item for item in store.rows("quality_check_item")
                if safe_int(item.get("batch_id")) == batch_id
            ]
        elif run_id is not None and run_id != "":
            run_id = safe_int(run_id)
            # 已确认的轮次报告只归并同一执行轮的明细，绝不按实体/规则跨轮拼接。
            items = [
                item for item in store.rows("quality_check_item")
                if safe_int(item.get("run_id")) == run_id
            ]
        elif item_ids:
            id_set = {safe_int(x) for x in item_ids}
            items = [item for item in store.rows("quality_check_item") if safe_int(item.get("id")) in id_set]
        return sorted(items, key=lambda x: safe_int(x.get("id")))

    def _batches_for_items(self, items: list[dict[str, Any]]) -> list[dict[str, Any]]:
        batch_ids = []
        for item in items:
            bid = item.get("batch_id")
            if bid is not None and bid not in batch_ids:
                batch_ids.append(bid)
        batches = []
        for bid in batch_ids:
            batch = quality_rule_service.get_batch(safe_int(bid))
            if batch:
                batches.append(batch)
        return batches

    def get_report(self, entry_id: int) -> dict[str, Any] | None:
        return self.get_report_detail(entry_id)

    def get_report_detail(self, entry_id: int) -> dict[str, Any] | None:
        report = self._get_report_row(entry_id)
        if report is None:
            return None
        items = self._items_for_scope(report)
        batches = self._batches_for_items(items)
        run = None
        is_batch_report = report.get("batch_id") not in (None, "") or report.get("check_batch_id") not in (None, "")
        if report.get("run_id") and not is_batch_report:
            run = quality_rule_service.get_run(safe_int(report["run_id"]))

        # 轮次报告使用轮次口径分组；单批次报告只按本批次明细分组。
        if run is not None:
            caliber_groups = run.get("caliber_groups", [])
        else:
            caliber_groups = quality_rule_service._caliber_groups(batches, items)

        hit_items = [item for item in items if item.get("hit") is True]
        invalid_items = [item for item in items if item.get("hit") is None]
        total = len(items) if items else safe_int(report.get("检查总数"), 0)
        hits = len(hit_items) if items else safe_int(report.get("命中数"), 0)
        invalid = len(invalid_items) if items else safe_int(report.get("无效检查数"), 0)
        score = score_counts(total, hits, invalid)

        detail = dict(report)
        detail.update({
            "items": items,
            "rule_outputs": items,
            "check_items": items,
            "actual_hits": hit_items,
            "hits_detail": hit_items,
            "invalid_items": invalid_items,
            "batches": batches,
            "check_batches": batches,
            "caliber_groups": caliber_groups,
            "run": run,
            "execution_round": report.get("run_no") or (run or {}).get("run_no"),
            "检查批次明细": batches,
            "归并明细": items,
            "真实规则输出": items,
            "hit_count_actual": len(hit_items),
            "invalid_count_actual": len(invalid_items),
            "mixed_threshold": len({
                (str(i.get("threshold_input", "")), str(i.get("adopted_threshold", "")))
                for i in items
            }) > 1,
            "reproduction_note": (
                "本报告只归并同一执行轮/检查批次保存的真实规则输出；"
                "每条明细包含检查时阈值、有效比例和判定理由，重算不读取规则当前阈值。"
            ),
        })
        if items:
            detail["检查总数"] = str(total)
            detail["命中数"] = str(hits)
            detail["无效检查数"] = str(len(invalid_items))
            detail.update(score)
        if not items and not report.get("manual_count_only"):
            detail["reproducible"] = False
            detail["detail_warning"] = (
                "该报告没有关联结构化检查批次；只能复算登记的汇总数，"
                "无法指出具体命中采用了哪组检查。"
            )
        return detail

    # ---- 创建批次/轮次报告 ----

    def _report_base_from_score(self, total: int, hits: int) -> dict[str, Any]:
        score = score_counts(total, hits)
        return {
            "检查总数": str(total),
            "命中数": str(hits),
            "无效检查数": "0",
            "评分结果": score["评分结果"],
            "score": score["score"],
            "score_ratio": score["score_ratio"],
            "score_decimal": score.get("score_decimal"),
            "score_percent": score["score_percent"],
        }

    def create_report_from_batch(self, batch_id: int) -> dict[str, Any]:
        batch = quality_rule_service.get_batch(batch_id)
        if batch is None:
            return {"ok": False, "message": f"检查批次 {batch_id} 不存在"}
        results = store.rows(self.MODULE)
        report_id = next_id(results)
        total = safe_int(batch.get("total"), len(batch.get("items", [])))
        hits = safe_int(batch.get("hit_count"), 0)
        invalid = safe_int(batch.get("invalid_count"), 0)
        score = score_counts(total, hits, invalid)
        report: dict[str, Any] = {
            "id": report_id,
            "报告批次": f"QRPT-B{batch_id:04d}-{report_id}",
            "实体编码": batch.get("实体编码", ""),
            "检查总数": str(total),
            "命中数": str(hits),
            "无效检查数": str(invalid),
            "评分结果": score["评分结果"],
            "score": score["score"],
            "score_ratio": score["score_ratio"],
            "score_decimal": score.get("score_decimal"),
            "score_percent": score["score_percent"],
            "status": "已生成",
            "pending": False,
            "abnormal": hits > 0 or invalid > 0,
            "confirmed": True,
            "确认状态": "已确认",
            "rule_id": batch.get("rule_id"),
            "run_id": batch.get("run_id"),
            "run_no": batch.get("run_no"),
            "执行轮次": batch.get("run_no"),
            "batch_id": batch_id,
            "check_batch_id": batch_id,
            "check_batch_no": batch.get("batch_no"),
            "检查批次": batch.get("batch_no"),
            "check_batch_ids": [batch_id],
            "阈值口径": batch.get("threshold_input", ""),
            "threshold_input": batch.get("threshold_input", ""),
            "有效阈值": batch.get("有效阈值", ""),
            "effective_threshold": batch.get("effective_threshold"),
            "threshold_snapshot": batch.get("threshold_snapshot"),
            "rule_version": batch.get("rule_version"),
            "data_source": "check_batch",
            "reproducible": True,
            "created_at": now_iso(),
            "generated_at": now_iso(),
        }
        results.append(report)
        return {"ok": True, "report_id": report_id, "report": self.get_report_detail(report_id)}

    def create_report_from_run(self, run_id: int, *, create_batch_reports: bool = False) -> dict[str, Any]:
        run = quality_rule_service.get_run(run_id)
        if run is None:
            return {"ok": False, "message": f"检查轮次 {run_id} 不存在"}

        batch_report_ids: list[int] = []
        if create_batch_reports:
            for batch in run.get("batches", []):
                created = self.create_report_from_batch(safe_int(batch.get("id")))
                if created.get("ok"):
                    batch_report_ids.append(safe_int(created.get("report_id")))

        results = store.rows(self.MODULE)
        report_id = next_id(results)
        total = safe_int(run.get("total"), len(run.get("items", [])))
        hits = safe_int(run.get("hit_count"), 0)
        invalid = safe_int(run.get("invalid_count"), 0)
        score = score_counts(total, hits, invalid)
        batch_nos = [b.get("batch_no") for b in run.get("batches", [])]
        raw_thresholds = [
            str(g.get("threshold_input", "")) for g in run.get("caliber_groups", [])
        ]
        report: dict[str, Any] = {
            "id": report_id,
            "报告批次": f"QRPT-R{run_id:04d}-{report_id}",
            "实体编码": run.get("实体编码", ""),
            "检查总数": str(total),
            "命中数": str(hits),
            "无效检查数": str(invalid),
            "评分结果": score["评分结果"],
            "score": score["score"],
            "score_ratio": score["score_ratio"],
            "score_decimal": score.get("score_decimal"),
            "score_percent": score["score_percent"],
            "status": "已生成",
            "pending": False,
            "abnormal": hits > 0 or invalid > 0,
            "confirmed": True,
            "确认状态": "已确认",
            "rule_id": run.get("rule_id"),
            "run_id": run_id,
            "run_no": run.get("run_no"),
            "执行轮次": run.get("run_no"),
            "batch_id": None,
            "check_batch_ids": [safe_int(b.get("id")) for b in run.get("batches", [])],
            "batch_report_ids": batch_report_ids,
            "检查批次": "、".join(str(x) for x in batch_nos),
            "check_batch_nos": batch_nos,
            "阈值口径": "；".join(raw_thresholds),
            "threshold_input": "；".join(raw_thresholds),
            "有效阈值": "；".join(str(g.get("有效阈值") or format_rate(g.get("effective_threshold"))) for g in run.get("caliber_groups", [])),
            "effective_thresholds": [g.get("effective_threshold") for g in run.get("caliber_groups", [])],
            "thresholds": [g.get("effective_threshold") for g in run.get("caliber_groups", [])],
            "caliber_groups": run.get("caliber_groups", []),
            "mixed_threshold": bool(run.get("mixed_threshold")),
            "口径混合": bool(run.get("mixed_threshold")),
            "aggregation_note": (
                "同一执行轮内各批次按其检查时保存的阈值分别判定；"
                "汇总命中数只统计真实 hit=true 的输出，不用最新规则重判。"
                if run.get("mixed_threshold")
                else "同一执行轮使用同一阈值口径。"
            ),
            "归并说明": (
                "前半轮 0.90 与后半轮 0.97 的明细分组展示，不把两种口径伪造成同一个阈值结论。"
                if run.get("mixed_threshold")
                else "报告仅归并同一执行轮的规则命中。"
            ),
            "data_source": "check_run",
            "reproducible": True,
            "created_at": now_iso(),
            "generated_at": now_iso(),
        }
        results.append(report)
        run_row = store.find("quality_check_run", run_id)
        if run_row is not None:
            ids = run_row.setdefault("report_ids", [])
            ids.append(report_id)
        return {"ok": True, "report_id": report_id, "report": self.get_report_detail(report_id)}

    # ---- 状态动作/重算 ----

    def run_action(self, entry_id: int, action: str) -> tuple[dict[str, Any] | None, str]:
        if action == "生成报告":
            result = self.generate_report(entry_id)
            entry = store.find(self.MODULE, entry_id)
            if not result.get("ok"):
                return None, str(result.get("message") or "报告生成失败")
            return self.decorate_report(entry), str(result.get("message") or "质量报告已生成")
        if action == "重试生成":
            retry = self.retry_generate(entry_id, "")
            if not retry.get("ok"):
                return None, str(retry.get("message") or "报告不能重试")
            result = self.generate_report(entry_id)
            entry = store.find(self.MODULE, entry_id)
            if not result.get("ok"):
                return None, str(result.get("message") or "重试生成失败")
            return self.decorate_report(entry), "质量报告已按原检查批次重新生成"
        return super().run_action(entry_id, action)

    def generate_report(self, entry_id: int) -> dict[str, Any]:
        """汇总同一轮/批次的真实规则命中生成质量报告并计算评分。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"ok": False, "message": "质量结果不存在"}
        if entry.get("status") not in ("生成中", "生成失败", "已生成"):
            return {"ok": False, "message": "报告状态不允许生成"}

        detail = self.get_report_detail(entry_id) or {}
        items = detail.get("items") or []
        raw_total = entry.get("检查总数", "")
        raw_hits = entry.get("命中数", "")

        if items:
            total = len(items)
            hits = sum(1 for item in items if item.get("hit") is True)
            invalid = sum(1 for item in items if item.get("hit") is None)
        else:
            total_text = str(raw_total or "").strip()
            hits_text = str(raw_hits or "").strip()
            if total_text and safe_int(total_text, -1) < 0:
                entry["status"] = "生成失败"
                entry["abnormal"] = True
                entry["生成说明"] = f"检查总数不是有效整数：{total_text}"
                return {"ok": False, "message": entry["生成说明"]}
            if hits_text and safe_int(hits_text, -1) < 0:
                entry["status"] = "生成失败"
                entry["abnormal"] = True
                entry["生成说明"] = f"命中数不是有效整数：{hits_text}"
                return {"ok": False, "message": entry["生成说明"]}
            total = safe_int(total_text, 0)
            hits = safe_int(hits_text, 0)
            invalid = safe_int(entry.get("无效检查数"), 0)
            if hits > total:
                entry["status"] = "生成失败"
                entry["abnormal"] = True
                entry["生成说明"] = "命中数超过检查总数，数据异常"
                return {"ok": False, "message": "命中数超过检查总数，数据异常"}

        score = score_counts(total, hits, invalid)
        if items:
            batch_nos = []
            for item in items:
                batch_no = item.get("batch_no") or item.get("check_batch_no")
                if batch_no and batch_no not in batch_nos:
                    batch_nos.append(batch_no)
            if batch_nos:
                entry["检查批次"] = "、".join(batch_nos)
                entry["check_batch_nos"] = batch_nos
        entry["检查总数"] = str(total)
        entry["命中数"] = str(hits)
        entry["无效检查数"] = str(invalid)
        entry["评分结果"] = score["评分结果"]
        entry["score"] = score["score"]
        entry["score_ratio"] = score["score_ratio"]
        entry["score_decimal"] = score.get("score_decimal")
        entry["score_percent"] = score["score_percent"]
        entry["status"] = "已生成"
        entry["pending"] = False
        entry["abnormal"] = hits > 0 or invalid > 0
        entry["generated_at"] = now_iso()
        entry["生成说明"] = (
            f"已归并 {total} 条真实规则输出，命中 {hits} 条，无效 {invalid} 条。"
            if items
            else "按登记汇总数生成；未关联结构化检查明细。"
        )
        self.decorate_report(entry)
        return {
            "ok": True,
            "message": entry["生成说明"],
            "score": score["评分结果"],
            "score_ratio": score["score_ratio"],
            "total": total,
            "hits": hits,
            "invalid": invalid,
        }

    def retry_generate(self, entry_id: int, fix_hint: str) -> dict[str, Any]:
        """失败重试：记录修复说明并重新进入生成流程。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return {"ok": False, "message": "质量结果不存在"}
        if entry.get("status") not in ("生成失败", "生成中"):
            return {"ok": False, "message": "报告未失败，无需重试"}
        entry["status"] = "生成中"
        entry["pending"] = True
        if fix_hint:
            entry["修复说明"] = fix_hint
        return {"ok": True, "message": "已重入生成队列"}

    def recalculate_report(self, entry_id: int) -> dict[str, Any]:
        return self.recompute_report(entry_id)

    def recompute_report(self, entry_id: int) -> dict[str, Any]:
        """按每条明细保存的当时阈值复算，规则当前值不参与。"""
        report = store.find(self.MODULE, entry_id)
        if report is None:
            return {"ok": False, "message": "质量报告不存在"}
        detail = self.get_report_detail(entry_id)
        items = (detail or {}).get("items") or []
        if not items:
            report["last_recomputed_at"] = now_iso()
            report["recompute_warning"] = "没有结构化检查明细，无法逐行复算当时命中理由。"
            generated = self.generate_report(entry_id)
            return {
                "ok": bool(generated.get("ok")),
                "message": "缺少检查批次明细，仅复算汇总比例；" + str(generated.get("message", "")),
                "report": self.get_report_detail(entry_id),
            }

        changed = 0
        for item in items:
            if "original_hit" not in item:
                item["original_hit"] = item.get("hit")
                item["原始命中"] = item.get("hit")
            if "original_reason" not in item:
                item["original_reason"] = item.get("reason") or item.get("判定说明")
                item["原始判定理由"] = item.get("original_reason")

            snap = threshold_snapshot(item.get("threshold_input", item.get("阈值口径", "")))
            adopted = item.get("adopted_threshold", item.get("effective_threshold"))
            if (not snap.get("threshold_valid")) and adopted is not None:
                try:
                    adopted_float = float(adopted)
                    snap["threshold"] = adopted_float
                    snap["effective_threshold"] = adopted_float
                    snap["threshold_valid"] = True
                    snap["valid"] = True
                    snap["effective_threshold_text"] = format_rate(adopted_float)
                except (TypeError, ValueError):
                    pass

            actual = item.get("actual_input", item.get("实际比例输入", item.get("actual_value")))
            judged = judge_rate(actual, threshold_meta=snap)
            previous_hit = item.get("hit")
            new_hit = judged.get("hit")
            if previous_hit != new_hit:
                changed += 1
                item.setdefault("revision_history", []).append({
                    "recomputed_at": now_iso(),
                    "previous_hit": previous_hit,
                    "recomputed_hit": new_hit,
                    "previous_reason": item.get("original_reason"),
                    "recomputed_reason": judged.get("reason"),
                    "threshold_snapshot": snap,
                })
            item["recomputed_hit"] = new_hit
            item["复算命中"] = new_hit
            item["hit"] = new_hit
            item["is_hit"] = new_hit
            item["命中"] = new_hit
            item["qualified"] = judged.get("qualified")
            item["passed"] = judged.get("passed")
            item["valid"] = judged.get("valid")
            item["reason"] = (
                str(judged.get("reason"))
                + " 本结果按检查批次保存的当时阈值复算；原始判定和理由已保留。"
            )
            item["判定说明"] = item["reason"]
            item["last_recomputed_at"] = now_iso()

        # 同步批次汇总，保证从原批次复查时数字也一致。
        for batch in (detail or {}).get("batches", []):
            batch_id = safe_int(batch.get("id"))
            batch_items = [i for i in items if safe_int(i.get("batch_id")) == batch_id]
            if batch_items:
                hits = sum(1 for i in batch_items if i.get("hit") is True)
                invalid = sum(1 for i in batch_items if i.get("hit") is None)
                table_batch = store.find("quality_check_batch", batch_id)
                if table_batch is not None:
                    table_batch["hit_count"] = hits
                    table_batch["命中数"] = hits
                    table_batch["invalid_count"] = invalid
                    table_batch["score"] = score_counts(len(batch_items), hits, invalid)

        generated = self.generate_report(entry_id)
        report["last_recomputed_at"] = now_iso()
        report["recomputed_lines"] = len(items)
        report["corrected_lines"] = changed
        report["recompute_basis"] = "quality_check_item.threshold_snapshot / adopted_threshold"
        return {
            "ok": True,
            "message": f"已按当时阈值复算 {len(items)} 条明细，修正 {changed} 条历史误判。",
            "changed": changed,
            "report": self.get_report_detail(entry_id),
            "generation": generated,
        }

    # ---- 旧接口修正 ----

    def consume_rule_hits(self, entry_id: int) -> list[dict[str, Any]]:
        """读取本报告关联轮次/批次中的真实规则命中，不再按实体跨轮拼接今日计数。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None:
            return []
        detail = self.get_report_detail(entry_id)
        return (detail or {}).get("actual_hits", [])

    def push_stats_overview(self, entry_id: int) -> int:
        """把评分结果推送到治理看板快照。"""
        entry = store.find(self.MODULE, entry_id)
        if entry is None or entry.get("status") != "已生成":
            return 0
        stats = store.rows("stats_overview")
        stat_id = next_id(stats)
        score_ratio = entry.get("score_ratio")
        if score_ratio is None:
            score_ratio, _ = normalize_rate(entry.get("评分结果", "0%"), "评分结果")
        score_ratio = float(score_ratio or 0)
        abnormal = score_ratio < 0.90
        stats.append({
            "id": stat_id,
            "统计时间": now_iso(),
            "实体编码": entry.get("实体编码", ""),
            "金记录数": entry.get("检查总数", "0"),
            "重复率": entry.get("评分结果", "0%"),
            "score_ratio": score_ratio,
            "分发延迟": "0",
            "status": "指标越界" if abnormal else "正常",
            "pending": abnormal,
            "abnormal": abnormal,
        })
        return stat_id

    def export_report_markdown(self, entry_id: int) -> str:
        """导出质量报告为 Markdown 文本，包含阈值、批次和逐行依据。"""
        detail = self.get_report_detail(entry_id)
        if detail is None:
            return ""
        lines = [
            f"# 质量报告 {detail.get('报告批次')}",
            f"- 实体编码: {detail.get('实体编码')}",
            f"- 执行轮次: {detail.get('run_no') or detail.get('执行轮次') or '未关联'}",
            f"- 检查批次: {detail.get('检查批次') or '未关联'}",
            f"- 阈值原输入: {detail.get('阈值口径')}",
            f"- 有效阈值: {detail.get('有效阈值')}",
            f"- 检查总数: {detail.get('检查总数')}",
            f"- 命中数: {detail.get('命中数')}",
            f"- 评分结果: {detail.get('评分结果')}",
            f"- 归并说明: {detail.get('归并说明') or detail.get('reproduction_note')}",
            "",
            "## 逐行检查依据",
        ]
        for item in detail.get("items", []):
            lines.append(
                f"- {item.get('记录标识')} / 批次 {item.get('batch_no')} / "
                f"输入 {item.get('actual_input')} / 有效比例 {item.get('actual_value')} / "
                f"阈值 {item.get('effective_threshold')} / hit={item.get('hit')} / "
                f"{item.get('reason')}"
            )
        if not detail.get("items"):
            lines.append("- 本报告未关联结构化检查明细。")
        return "\n".join(lines)

    def filter_by_score(self, min_score: float) -> list[dict[str, Any]]:
        """按评分阈值筛选低质量报告，供回捞重算。min_score 使用 0~1 比例。"""
        result: list[dict[str, Any]] = []
        for row in store.rows(self.MODULE):
            if row.get("status") != "已生成":
                continue
            ratio = row.get("score_ratio")
            if ratio is None:
                ratio, _ = normalize_rate(row.get("评分结果", "0%"), "评分结果")
            try:
                if float(ratio or 0) < float(min_score):
                    result.append(row)
            except (TypeError, ValueError):
                continue
        return result
