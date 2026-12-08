"""差异摘录签收、圈选修订申请、跨版本迁入与发布核验的领域服务。

所有工作流记录保存在同一个 ``diff_workflow`` 存储集合中（按 ``kind`` 区分），
一次操作在单个事务内完成，保证“报告—摘录—申请—资格—迁入件—发布单”的关联一致。

场景主线（与验收脚本对应）：

* 两份都含“三日”的合同对照，第二处“三日→五日”被鼠标圈选，从预览发起修订；
* 申请随附圈选时的冻结段落快照；接单也可核实当前版本，对不上则 ``待核``，
  且绝不跳到其它同文片段；
* 同一报告同一段落重复申请只受理一次，不同段落可各有一笔；
* 甲凭原报告签收第二段摘录；乙持有同一笔未执行修订的迁入资格；
* 新版删除第一段、第二段移位后：
  - 路径 A：甲核准原摘录 → 生成必须由乙完成的迁入件 → 乙重验并迁入 → 甲签发发布单；
  - 路径 B：甲当场转交乙 → 乙重验新版选区并直接签发 → 乙签发发布单；
* 只保存旧摘录、没有人核验现行段落时，同一新版的发布尝试必须保持 ``待核``。
"""
from __future__ import annotations

from datetime import datetime
from difflib import SequenceMatcher
from typing import Any

from app.services.base import BaseModuleService
from app.services.diff_markup import (
    build_marked_paragraph,
    find_occurrences,
    global_ordinal,
    locate_anchor,
    split_paragraphs,
    strip_markers,
    text_hash,
)
from app.store import store


def now_text() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


class DiffWorkflowService(BaseModuleService):
    MODULE = "diff_workflow"
    ENTITY = "差异摘录工作流"
    OPERATION_TERM = "发起修订"
    LIST_FIELDS = ["code", "kind", "title", "status"]
    REQUIRED_FIELDS: list[str] = []
    STATUS_ORDER = ["草稿", "已确认"]
    ACTION_RULES: dict[str, str] = {}

    # ------------------------------------------------------------------ 基础
    def _rows(self) -> list[dict[str, Any]]:
        return store.rows(self.MODULE)

    @staticmethod
    def _next_id(rows: list[dict[str, Any]]) -> int:
        return max((int(r.get("id", 0)) for r in rows), default=0) + 1

    @staticmethod
    def _code(rows: list[dict[str, Any]], kind: str, prefix: str) -> str:
        n = sum(1 for r in rows if r.get("kind") == kind) + 1
        return f"{prefix}-{n:04d}"

    def _find(self, entity_id: int, kind: str | None = None) -> dict[str, Any] | None:
        row = store.find(self.MODULE, int(entity_id))
        if row is not None and (kind is None or row.get("kind") == kind):
            return row
        return None

    def state(self) -> dict[str, Any]:
        rows = self._rows()
        return {
            "versions": [r for r in rows if r["kind"] == "version"],
            "reports": [r for r in rows if r["kind"] == "report"],
            "excerpts": [r for r in rows if r["kind"] == "excerpt"],
            "applications": [r for r in rows if r["kind"] == "application"],
            "qualifications": [r for r in rows if r["kind"] == "qualification"],
            "migrations": [r for r in rows if r["kind"] == "migration"],
            "publish_orders": [r for r in rows if r["kind"] == "publish_order"],
        }

    def reset(self) -> dict[str, Any]:
        with store.edit(self.MODULE):
            records = store.rows(self.MODULE)
            records.clear()
        # 同时清掉镜像到比对报告模块的工作流报告，保证可重复演练。
        with store.edit("compare_report"):
            cr_rows = store.rows("compare_report")
            cr_rows[:] = [r for r in cr_rows if not r.get("workflow_report_id")]
        return {"ok": True, "message": "差异工作流数据已重置"}

    # ------------------------------------------------------------- 合同版本
    def register_version(
        self,
        text: str,
        *,
        name: str = "未命名合同",
        version_label: str = "V1",
        role: str = "original",
        operator: str = "经办人",
        code: str | None = None,
        derived_from: int | None = None,
    ) -> dict[str, Any]:
        if not text or not text.strip():
            raise ValueError("合同文本不能为空")
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            vid = self._next_id(rows)
            paragraphs = split_paragraphs(text)
            version = {
                "id": vid,
                "kind": "version",
                "code": code or self._code(rows, "version", "VER"),
                "name": name,
                "version_label": version_label,
                "role": role,  # original 原合同基线 / revised 比对新稿 / current 待发布现行新版
                "text": text,
                "paragraphs": paragraphs,
                "content_hash": text_hash(text),
                "derived_from": derived_from,
                "created_by": operator,
                "created_at": now_text(),
                "status": "已确认",
            }
            rows.append(version)
            return dict(version)

    def list_versions(self) -> list[dict[str, Any]]:
        return [r for r in self._rows() if r["kind"] == "version"]

    def get_version(self, version_id: int) -> dict[str, Any] | None:
        return self._find(version_id, "version")

    # ------------------------------------------------------------- 生成报告
    def create_report_from_texts(
        self,
        original_text: str,
        revised_text: str,
        *,
        name: str | None = None,
        operator: str = "经办人",
        original_name: str = "原合同",
        revised_name: str = "新合同",
        regenerated_of: int | None = None,
    ) -> dict[str, Any]:
        """直接用两段合同文本登记两个版本并生成带标记的比对报告。"""
        if not (original_text or "").strip() or not (revised_text or "").strip():
            raise ValueError("原合同文本与新合同文本都不能为空")
        original_version = self.register_version(
            original_text, name=original_name, version_label="V-原", role="original", operator=operator
        )
        revised_version = self.register_version(
            revised_text, name=revised_name, version_label="V-新", role="revised", operator=operator
        )
        return self.create_report(
            original_version["id"],
            revised_version["id"],
            name=name or f"{original_name} 与 {revised_name} 对照",
            operator=operator,
            regenerated_of=regenerated_of,
        )

    def create_report(
        self,
        original_version_id: int,
        revised_version_id: int,
        *,
        name: str | None = None,
        operator: str = "经办人",
        regenerated_of: int | None = None,
    ) -> dict[str, Any]:
        original = self.get_version(original_version_id)
        revised = self.get_version(revised_version_id)
        if original is None or revised is None:
            raise ValueError("比对所用合同版本不存在")

        # 先在 compare_report 模块占一个镜像行 id（复用既有列表/导出契约）。
        with store.edit("compare_report"):
            cr_rows = store.rows("compare_report")
            mirror_id = max((int(r.get("id", 0)) for r in cr_rows), default=0) + 1

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            # 事务内用单调分配器发号，避免报告与其摘录拿到相同 id。
            next_entity_id = self._next_id(rows)
            report_id = next_entity_id
            next_entity_id += 1
            report_code = self._code(rows, "report", "RPT")

            # 段落级对齐：用 SequenceMatcher 对齐自然段，再对每对做字符级标记。
            old_paras = original["paragraphs"]
            new_paras = revised["paragraphs"]
            para_sm = SequenceMatcher(
                None,
                [p["text"] for p in old_paras],
                [p["text"] for p in new_paras],
                autojunk=False,
            )
            excerpts: list[dict[str, Any]] = []
            stats = {"added": 0, "removed": 0, "modified": 0}
            for tag, i1, i2, j1, j2 in para_sm.get_opcodes():
                if tag == "equal":
                    continue
                old_slice = old_paras[i1:i2]
                new_slice = new_paras[j1:j2]
                pair_count = max(len(old_slice), len(new_slice), 1)
                for k in range(pair_count):
                    old_para = old_slice[k] if k < len(old_slice) else None
                    new_para = new_slice[k] if k < len(new_slice) else None
                    old_text = old_para["text"] if old_para else ""
                    new_text = new_para["text"] if new_para else ""
                    built = build_marked_paragraph(old_text, new_text)
                    if not built["spans"]:
                        continue
                    op_kinds = {s["op"] for s in built["spans"]}
                    if "replace" in op_kinds:
                        stats["modified"] += 1
                    stats["removed"] += sum(1 for s in built["spans"] if s["op"] in ("delete", "replace"))
                    stats["added"] += sum(1 for s in built["spans"] if s["op"] in ("insert", "replace"))

                    excerpt_id = next_entity_id
                    next_entity_id += 1
                    excerpt = {
                        "id": excerpt_id,
                        "kind": "excerpt",
                        "code": f"EXC-{len([r for r in rows if r.get('kind') == 'excerpt']) + 1:04d}",
                        "report_id": report_id,
                        "paragraph_index": old_para["index"] if old_para else (new_para["index"] if new_para else k),
                        "revised_paragraph_index": new_para["index"] if new_para else None,
                        "pid": old_para["pid"] if old_para else (new_para["pid"] if new_para else None),
                        "original_text": old_text,
                        "revised_text": new_text,
                        "marked_text": built["marked_text"],
                        "segments": built["segments"],
                        "spans": built["spans"],
                        "signoffs": [],
                        "signed_by": None,
                        "signed_at": None,
                        "created_at": now_text(),
                    }
                    rows.append(excerpt)
                    excerpts.append(excerpt)

            excerpts.sort(key=lambda e: e["paragraph_index"])
            marker_text = "\n".join(
                f"第{e['paragraph_index'] + 1}段：{e['marked_text']}" for e in excerpts
            )
            summary_text = (
                f"增加{stats['added']}处，删除{stats['removed']}处，修改{stats['modified']}处"
            )
            report = {
                "id": report_id,
                "kind": "report",
                "code": report_code,
                "title": name or f"{original['name']} → {revised['name']}",
                "original_version_id": original["id"],
                "revised_version_id": revised["id"],
                "original_contract_no": f"CONT-W{original['id']:04d}",
                "new_contract_no": f"CONT-W{revised['id']:04d}",
                "marker_text": marker_text,
                "summary_text": summary_text,
                "stats": stats,
                "excerpt_ids": [e["id"] for e in excerpts],
                "regenerated_of": regenerated_of,
                "mirror_report_id": mirror_id,
                "operator": operator,
                "status": "已确认",
                "pending": False,
                "created_at": now_text(),
            }
            rows.append(report)

        # 镜像到通用比对报告模块：列表与 CSV 导出读到的 差异摘要 即同一段标记文字。
        with store.edit("compare_report"):
            cr_rows = store.rows("compare_report")
            cr_rows.append(
                {
                    "id": mirror_id,
                    "原合同号": report["original_contract_no"],
                    "新合同号": report["new_contract_no"],
                    "差异摘要": marker_text,
                    "登记编号": f"COMP-{mirror_id:04d}",
                    "负责人": operator or "系统",
                    "生效版本": "V1",
                    "附注": f"{summary_text}；{report_code} 可签收差异摘录",
                    "status": "已确认",
                    "pending": False,
                    "abnormal": False,
                    "workflow_report_id": report_id,
                }
            )

        return self.get_report(report_id)  # type: ignore[return-value]

    def list_reports(self) -> list[dict[str, Any]]:
        return sorted(
            (r for r in self._rows() if r["kind"] == "report"),
            key=lambda r: r["id"],
            reverse=True,
        )

    def get_report(self, report_id: int) -> dict[str, Any] | None:
        report = self._find(report_id, "report")
        if report is None:
            return None
        report = dict(report)
        report["excerpts"] = [
            dict(e) for e in self._rows()
            if e["kind"] == "excerpt" and e["report_id"] == report_id
        ]
        report["versions"] = {
            "original": self.get_version(report["original_version_id"]),
            "revised": self.get_version(report["revised_version_id"]),
        }
        return report

    def list_excerpts(self, report_id: int | None = None) -> list[dict[str, Any]]:
        excerpts = [r for r in self._rows() if r["kind"] == "excerpt"]
        if report_id is not None:
            excerpts = [e for e in excerpts if e["report_id"] == report_id]
        return sorted(excerpts, key=lambda e: (e["report_id"], e["paragraph_index"]))

    # ------------------------------------------------------------- 摘录签收
    def sign_excerpt(self, excerpt_id: int, operator: str, remark: str = "") -> dict[str, Any]:
        operator = (operator or "").strip() or "经办人"
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            excerpt = self._find(excerpt_id, "excerpt")
            if excerpt is None:
                raise KeyError(f"差异摘录 {excerpt_id} 不存在")
            signoff = {"person": operator, "at": now_text(), "remark": remark}
            excerpt.setdefault("signoffs", []).append(signoff)
            excerpt["signed_by"] = operator
            excerpt["signed_at"] = signoff["at"]

            application = next(
                (a for a in rows if a["kind"] == "application" and a.get("excerpt_id") == excerpt_id),
                None,
            )
            qualification = None
            if application is not None:
                exists = any(
                    q["kind"] == "qualification"
                    and q.get("app_id") == application["id"]
                    and q.get("type") == "原摘录签收"
                    and q.get("holder") == operator
                    for q in rows
                )
                if not exists:
                    qid = self._next_id(rows)
                    qualification = {
                        "id": qid,
                        "kind": "qualification",
                        "code": self._code(rows, "qualification", "QUAL"),
                        "app_id": application["id"],
                        "holder": operator,
                        "type": "原摘录签收",
                        "source": "signoff",
                        "status": "有效",
                        "note": f"凭 {application.get('report_code')} 原报告签收第{excerpt['paragraph_index'] + 1}段摘录",
                        "created_at": now_text(),
                    }
                    rows.append(qualification)
            return {
                "ok": True,
                "message": f"差异摘录 {excerpt['code']} 已由 {operator} 签收",
                "excerpt": dict(excerpt),
                "qualification": dict(qualification) if qualification else None,
            }

    # ------------------------------------------------------------- 圈选发起修订
    def create_application(self, payload: dict[str, Any]) -> dict[str, Any]:
        report_id = int(payload["report_id"])
        report = self._find(report_id, "report")
        if report is None:
            raise KeyError(f"比对报告 {report_id} 不存在")

        excerpt = None
        if payload.get("excerpt_id"):
            excerpt = self._find(int(payload["excerpt_id"]), "excerpt")
        if excerpt is None and payload.get("paragraph_index") is not None:
            excerpt = next(
                (
                    e for e in self._rows()
                    if e["kind"] == "excerpt"
                    and e["report_id"] == report_id
                    and e["paragraph_index"] == int(payload["paragraph_index"])
                ),
                None,
            )
        if excerpt is None:
            # 兜底：取报告中与圈选文本相交的第一条摘录。
            selected = str(payload.get("selected_text") or payload.get("text") or "")
            for e in self.list_excerpts(report_id):
                if selected and (selected in e["original_text"] or e["original_span_in_text"]):
                    excerpt = e
                    break
        if excerpt is None:
            raise ValueError("圈选位置对应的差异摘录不存在，请先在预览中圈选差异标记")

        operator = (payload.get("operator") or "发起人").strip()
        assignee = (payload.get("assignee") or "").strip()
        if not assignee:
            raise ValueError("请填写接单人")

        paragraph_index = int(excerpt["paragraph_index"])
        # 同一段落（同一报告 + 同一段）的在途申请只受理一次。
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            duplicate = next(
                (
                    a for a in rows
                    if a["kind"] == "application"
                    and a.get("report_id") == report_id
                    and a.get("paragraph_index") == paragraph_index
                    and a.get("status") not in ("已取消", "已驳回")
                ),
                None,
            )
            if duplicate is not None:
                return {
                    "ok": False,
                    "message": (
                        f"第{paragraph_index + 1}段已有在途修订单 {duplicate['code']}，"
                        "同一段重复申请只受理一次"
                    ),
                    "application": dict(duplicate),
                    "duplicate": True,
                }

            anchor = self._resolve_circle_anchor(excerpt, payload)
            original_version = self.get_version(report["original_version_id"])
            paragraphs = original_version["paragraphs"] if original_version else []
            global_ord = global_ordinal(paragraphs, paragraph_index, anchor["token"])
            anchor["global_ordinal"] = global_ord

            app_id = self._next_id(rows)
            app_code = self._code(rows, "application", "REV")
            frozen = {
                "version_id": report["original_version_id"],
                "version_code": original_version["code"] if original_version else None,
                "version_label": original_version["version_label"] if original_version else None,
                "version_hash": original_version["content_hash"] if original_version else None,
                "paragraphs": paragraphs,  # 冻结圈选时的整版段落随申请交付
                "paragraph_index": paragraph_index,
                "pid": excerpt.get("pid"),
                "text": excerpt["original_text"],
                "marked_text": excerpt["marked_text"],
                "hash": text_hash(excerpt["original_text"]),
                "anchor": anchor,
                "frozen_at": now_text(),
            }
            application = {
                "id": app_id,
                "kind": "application",
                "code": app_code,
                "title": payload.get("title") or f"第{paragraph_index + 1}段修订：{anchor['token']}→{self._suggested_token(excerpt, anchor)}",
                "report_id": report_id,
                "report_code": report["code"],
                "mirror_report_id": report.get("mirror_report_id"),
                "excerpt_id": excerpt["id"],
                "excerpt_code": excerpt["code"],
                "paragraph_index": paragraph_index,
                "pid": excerpt.get("pid"),
                "anchor": anchor,
                "frozen": frozen,
                "suggested_text": self._suggested_token(excerpt, anchor),
                "operator": operator,
                "assignee": assignee,
                "status": "待接单",
                "pending": True,
                "location_mode": None,
                "resolution": None,
                "last_verify": None,
                "accepted_by": None,
                "accepted_at": None,
                "transferred_to": None,
                "executed_at": None,
                "created_at": now_text(),
            }
            rows.append(application)

            # 接单人同步获得“将未生效修订迁入新版”的资格（两张资格指向同一笔修订）。
            qid = self._next_id(rows)
            qualification = {
                "id": qid,
                "kind": "qualification",
                "code": self._code(rows, "qualification", "QUAL"),
                "app_id": app_id,
                "holder": assignee,
                "type": "迁入执行",
                "source": "assignment",
                "status": "有效",
                "note": f"接单人 {assignee} 获得修订单 {app_code} 的新版迁入资格",
                "created_at": now_text(),
            }
            rows.append(qualification)
            application["qualification_id"] = qid

        return {
            "ok": True,
            "message": f"修订申请 {app_code} 已受理，接单人：{assignee}；圈选版本已冻结随单交付",
            "application": application,
            "qualification": qualification,
        }

    @staticmethod
    def _suggested_token(excerpt: dict[str, Any], anchor: dict[str, Any]) -> str:
        token = anchor.get("token") or ""
        for span in excerpt.get("spans", []):
            if span.get("original_span") and token and token in span["original_span"]:
                return span.get("revised_span") or ""
            if span.get("original_range") and anchor.get("start") is not None:
                s, e = span["original_range"]
                if s <= int(anchor["start"]) < e:
                    return span.get("revised_span") or ""
        # 退化为片段里的替换对（三日→五日 这类单字替换）。
        for span in excerpt.get("spans", []):
            if span.get("op") == "replace" and span.get("original_span") == token:
                return span.get("revised_span") or ""
        return ""

    @staticmethod
    def _resolve_circle_anchor(excerpt: dict[str, Any], payload: dict[str, Any]) -> dict[str, Any]:
        """把前端圈选数据核对为段内精确锚点，序号以后端重算为准。"""
        para_text = excerpt["original_text"]
        circle = payload.get("circle") if isinstance(payload.get("circle"), dict) else payload
        token = str(circle.get("token") or "").strip()
        start = circle.get("start")
        end = circle.get("end")
        selected = str(circle.get("selected_text") or circle.get("text") or token or "")

        # 若圈选落在某个变更跨度上，以摘录记录的原段范围为准。
        matched_span = None
        if start is not None and end is not None:
            try:
                si, ei = int(start), int(end)
                for span in excerpt.get("spans", []):
                    rng = span.get("original_range") or []
                    if len(rng) == 2 and rng[0] <= si and ei <= rng[1] and span.get("original_span"):
                        matched_span = span
                        break
            except (TypeError, ValueError):
                matched_span = None

        if matched_span is not None:
            token = matched_span["original_span"]
            start, end = matched_span["original_range"]
        elif token and token in para_text:
            if start is None:
                occs = find_occurrences(para_text, token)
                # 前端给了段内序号就用它，否则取与选中文本相交的出现。
                ordinal = int(circle.get("para_ordinal") or circle.get("ordinal") or 1)
                if 1 <= ordinal <= len(occs):
                    occ = occs[ordinal - 1]
                elif selected and selected in para_text:
                    pos = para_text.find(selected)
                    occ = next((o for o in occs if o["start"] <= pos < o["end"]), occs[0])
                else:
                    occ = occs[0]
                start, end = occ["start"], occ["end"]
        elif selected and selected in para_text:
            pos = para_text.find(selected)
            token = selected
            start, end = pos, pos + len(selected)
        else:
            raise ValueError("圈选内容无法在原段文本中对应，请重新圈选差异标记")

        if start is None or end is None or para_text[start:end] != token:
            # 范围与文本不一致时，按 token 重新定位，避免伪造偏移。
            occs = find_occurrences(para_text, token)
            if not occs:
                raise ValueError("圈选锚点在原段中不存在")
            occ = occs[0]
            start, end = occ["start"], occ["end"]

        occs = find_occurrences(para_text, token)
        para_ordinal = next(
            (o["ordinal"] for o in occs if o["start"] == start and o["end"] == end), 1
        )
        return {
            "token": token,
            "start": int(start),
            "end": int(end),
            "selected_text": para_text[int(start):int(end)],
            "para_ordinal": para_ordinal,
        }

    def list_applications(self) -> list[dict[str, Any]]:
        return sorted(
            (r for r in self._rows() if r["kind"] == "application"),
            key=lambda r: r["id"],
            reverse=True,
        )

    def get_application(self, app_id: int) -> dict[str, Any] | None:
        app = self._find(app_id, "application")
        return dict(app) if app else None

    # ------------------------------------------------------------- 接单与核验
    def accept_application(
        self, app_id: int, operator: str, mode: str = "freeze", version_id: int | None = None
    ) -> dict[str, Any]:
        operator = (operator or "").strip() or "接单人"
        with store.edit(self.MODULE):
            app = self._find(app_id, "application")
            if app is None:
                raise KeyError(f"修订单 {app_id} 不存在")
            if app.get("status") == "已取消":
                return {"ok": False, "message": f"修订单 {app['code']} 已取消"}

            if mode == "current":
                if version_id is None:
                    raise ValueError("当前版本核验需要指定 version_id")
                version = self.get_version(version_id)
                if version is None:
                    raise KeyError(f"合同版本 {version_id} 不存在")
                result = locate_anchor(
                    version["paragraphs"],
                    anchor_token=app["anchor"]["token"],
                    source_paragraph_text=app["frozen"]["text"],
                    source_paragraph_index=app["paragraph_index"],
                    para_ordinal=app["anchor"].get("para_ordinal"),
                )
                result["version_id"] = version_id
                app["last_verify"] = {"by": operator, "at": now_text(), **result}
                if result["status"] == "已对应":
                    app["status"] = "已接单"
                    app["location_mode"] = "current"
                    app["resolution"] = result
                    app["accepted_by"] = operator
                    app["accepted_at"] = now_text()
                    message = f"接单成功：已在当前版本 {version['code']} 对应到同一处（{result['match']}）"
                else:
                    app["status"] = "待核"
                    app["location_mode"] = "current-pending"
                    app["resolution"] = result
                    message = "当前版本无法确认同一处，已转入待核；未跳转其它同文片段"
                return {"ok": True, "message": message, "application": dict(app), "resolution": result}

            # 默认：按冻结版本交付，随时打开当时圈到的那一段。
            frozen_location = {
                "status": "已对应",
                "match": "frozen-snapshot",
                "location": {
                    "version_id": app["frozen"]["version_id"],
                    "paragraph_index": app["paragraph_index"],
                    "pid": app.get("pid"),
                    "paragraph_text": app["frozen"]["text"],
                    "anchor": app["anchor"],
                    "description": (
                        f"冻结版本 {app['frozen'].get('version_label') or app['frozen'].get('version_code')} "
                        f"第{app['paragraph_index'] + 1}段「{app['anchor']['token']}」"
                        f"（全篇第{app['anchor'].get('global_ordinal', app['anchor'].get('para_ordinal'))}处）"
                    ),
                },
                "reason": "圈选时的段落版本已随申请冻结交付",
                "candidates": [],
            }
            app["status"] = "已接单"
            app["location_mode"] = "freeze"
            app["resolution"] = frozen_location
            app["accepted_by"] = operator
            app["accepted_at"] = now_text()
            return {
                "ok": True,
                "message": f"接单人 {operator} 已接单，可打开冻结的圈选原段 {app['code']}",
                "application": dict(app),
                "resolution": frozen_location,
            }

    def verify_current(self, app_id: int, version_id: int, operator: str = "核验人") -> dict[str, Any]:
        with store.edit(self.MODULE):
            app = self._find(app_id, "application")
            if app is None:
                raise KeyError(f"修订单 {app_id} 不存在")
            version = self.get_version(version_id)
            if version is None:
                raise KeyError(f"合同版本 {version_id} 不存在")
            result = locate_anchor(
                version["paragraphs"],
                anchor_token=app["anchor"]["token"],
                source_paragraph_text=app["frozen"]["text"],
                source_paragraph_index=app["paragraph_index"],
                para_ordinal=app["anchor"].get("para_ordinal"),
            )
            result["version_id"] = version_id
            app["last_verify"] = {"by": operator, "at": now_text(), **result}
            if result["status"] == "待核" and app.get("status") == "待接单":
                app["status"] = "待核"
            return {
                "ok": True,
                "application": dict(app),
                "resolution": result,
                "message": result["reason"],
            }

    # ------------------------------------------------------------- 迁入件
    def create_migration(
        self,
        app_id: int,
        target_version_id: int,
        *,
        operator: str,
        assignee: str,
        route: str = "approve",
    ) -> dict[str, Any]:
        """生成迁入件。

        route=approve：甲核准原摘录后生成，必须由 assignee（乙）完成；
        route=transfer：甲当场转交乙，由乙重验新版选区后直接签发。
        """
        operator = (operator or "").strip() or "甲"
        assignee = (assignee or "").strip() or "乙"
        target = self.get_version(target_version_id)
        if target is None:
            raise KeyError(f"目标合同版本 {target_version_id} 不存在")

        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            app = self._find(app_id, "application")
            if app is None:
                raise KeyError(f"修订单 {app_id} 不存在")
            excerpt = self._find(app["excerpt_id"], "excerpt")
            if excerpt is None:
                raise KeyError("修订单关联的差异摘录不存在")

            if route == "approve":
                if not excerpt.get("signoffs"):
                    return {
                        "ok": False,
                        "message": "请先由核准人签收/核准原报告摘录，再生成必须由经办人完成的迁入件",
                    }
                signers = {s.get("person") for s in excerpt["signoffs"]}
                if operator not in signers and not excerpt.get("signed_by"):
                    return {"ok": False, "message": f"{operator} 尚未签收该原摘录，不能核准生成迁入件"}

            existing = next(
                (
                    m for m in rows
                    if m["kind"] == "migration"
                    and m.get("app_id") == app_id
                    and m.get("target_version_id") == target_version_id
                    and m.get("status") not in ("已取消",)
                ),
                None,
            )
            if existing is not None:
                return {
                    "ok": True,
                    "message": f"迁入件 {existing['code']} 已存在，待办人：{existing['assignee']}",
                    "migration": dict(existing),
                    "duplicate": True,
                }

            mid = self._next_id(rows)
            migration = {
                "id": mid,
                "kind": "migration",
                "code": self._code(rows, "migration", "MIG"),
                "app_id": app_id,
                "app_code": app["code"],
                "report_id": app["report_id"],
                "excerpt_id": excerpt["id"],
                "route": route,  # approve 核准生成 / transfer 当场转交
                "creator": operator,
                "assignee": assignee,
                "target_version_id": target_version_id,
                "target_version_label": target["version_label"],
                "status": "待重验",
                "reverify": None,
                "applied": None,
                "issued_by": None,
                "created_at": now_text(),
            }
            rows.append(migration)

            # 确保乙持有迁入执行资格（两张资格对应同一笔修订）。
            if not any(
                q["kind"] == "qualification"
                and q.get("app_id") == app_id
                and q.get("type") == "迁入执行"
                and q.get("holder") == assignee
                for q in rows
            ):
                qid = self._next_id(rows)
                rows.append(
                    {
                        "id": qid,
                        "kind": "qualification",
                        "code": self._code(rows, "qualification", "QUAL"),
                        "app_id": app_id,
                        "holder": assignee,
                        "type": "迁入执行",
                        "source": "migration-" + route,
                        "status": "有效",
                        "note": f"迁入件 {migration['code']} 指派给 {assignee}",
                        "created_at": now_text(),
                    }
                )

            if route == "transfer":
                app["transferred_to"] = assignee
                app["transferred_by"] = operator
                app["transferred_at"] = now_text()

            action_label = "核准原摘录并生成迁入件" if route == "approve" else "当场转交"
            return {
                "ok": True,
                "message": f"{operator} 已{action_label}，迁入件 {migration['code']} 的待办人是 {assignee}",
                "migration": dict(migration),
            }

    def list_migrations(self) -> list[dict[str, Any]]:
        return sorted(
            (r for r in self._rows() if r["kind"] == "migration"),
            key=lambda r: r["id"],
            reverse=True,
        )

    def get_migration(self, migration_id: int) -> dict[str, Any] | None:
        m = self._find(migration_id, "migration")
        return dict(m) if m else None

    def _reverify(self, migration: dict[str, Any], operator: str) -> dict[str, Any]:
        app = self._find(migration["app_id"], "application")
        target = self.get_version(migration["target_version_id"])
        if app is None or target is None:
            raise KeyError("迁入件关联的修订单或目标版本不存在")
        result = locate_anchor(
            target["paragraphs"],
            anchor_token=app["anchor"]["token"],
            source_paragraph_text=app["frozen"]["text"],
            source_paragraph_index=app["paragraph_index"],
            para_ordinal=app["anchor"].get("para_ordinal"),
        )
        result["version_id"] = target["id"]
        migration["reverify"] = {"by": operator, "at": now_text(), **result}
        if result["status"] == "已对应":
            migration["status"] = "已重验"
        else:
            migration["status"] = "待核"
        return result

    def reverify_migration(self, migration_id: int, operator: str) -> dict[str, Any]:
        operator = (operator or "").strip() or "经办人"
        with store.edit(self.MODULE):
            migration = self._find(migration_id, "migration")
            if migration is None:
                raise KeyError(f"迁入件 {migration_id} 不存在")
            result = self._reverify(migration, operator)
            return {
                "ok": True,
                "message": "新版选区已重验：" + result["reason"],
                "migration": dict(migration),
                "resolution": result,
            }

    def apply_migration(self, migration_id: int, operator: str) -> dict[str, Any]:
        operator = (operator or "").strip() or "经办人"
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            migration = self._find(migration_id, "migration")
            if migration is None:
                raise KeyError(f"迁入件 {migration_id} 不存在")
            app = self._find(migration["app_id"], "application")
            excerpt = self._find(app["excerpt_id"], "excerpt") if app else None
            target = self._find(migration["target_version_id"], "version")
            if app is None or excerpt is None or target is None:
                raise KeyError("迁入件关联数据不完整")

            reverify = migration.get("reverify")
            if not reverify or reverify.get("status") != "已对应" or not reverify.get("location"):
                # 未重验则当场严格重验一次；仍对不上就拒绝迁入。
                result = self._reverify(migration, operator)
                if result["status"] != "已对应":
                    return {
                        "ok": False,
                        "message": "新版选区未能对应同一处，不能迁入；请先处理待核",
                        "migration": dict(migration),
                        "resolution": result,
                    }
                reverify = migration["reverify"]

            location = dict(reverify["location"])
            anchor = location.get("anchor") or {}
            start, end = int(anchor.get("start", -1)), int(anchor.get("end", -1))
            para_index = int(location["paragraph_index"])
            para = next((p for p in target["paragraphs"] if p["index"] == para_index), None)
            if para is None or start < 0 or end > len(para["text"]) or para["text"][start:end] != app["anchor"]["token"]:
                return {"ok": False, "message": "当前版本锚点范围已变化，需重新重验选区", "migration": dict(migration)}

            replacement = self._suggested_token(excerpt, app["anchor"]) or excerpt["spans"][0].get("revised_span", "")
            before = para["text"]
            new_para_text = before[:start] + replacement + before[end:]
            if new_para_text == before:
                return {"ok": False, "message": "迁入内容与现行文本一致，没有需要落地的改动", "migration": dict(migration)}

            para["text"] = new_para_text
            target["text"] = "\n".join(p["text"] for p in target["paragraphs"])
            target["content_hash"] = text_hash(target["text"])
            target.setdefault("history", []).append(
                {"at": now_text(), "by": operator, "migration_id": migration_id,
                 "before": before, "after": new_para_text,
                 "change": {"from": app["anchor"]["token"], "to": replacement}}
            )

            final_location = {
                **location,
                "anchor": {**anchor, "token": replacement, "text": replacement,
                           "start": start, "end": start + len(replacement)},
                "change": {"from": app["anchor"]["token"], "to": replacement},
                "description": (
                    f"现行新版第{para_index + 1}段（原报告第{app['paragraph_index'] + 1}段"
                    + ("，移位后位置" if para_index != app["paragraph_index"] else "")
                    + f"）：{app['anchor']['token']}→{replacement}"
                ),
            }
            migration["applied"] = {"by": operator, "at": now_text(), "final_location": final_location}
            migration["status"] = "已迁入"
            app["status"] = "已执行"
            app["executed_at"] = now_text()
            app["executed_by"] = operator
            return {
                "ok": True,
                "message": f"修订已落到现行合同 {target['code']}：{final_location['description']}",
                "migration": dict(migration),
                "application": dict(app),
                "final_location": final_location,
            }

    def verify_and_issue_migration(self, migration_id: int, operator: str) -> dict[str, Any]:
        """路径 B：乙重验新版选区后直接签发（重验 + 迁入 + 签发一次完成）。"""
        result = self.apply_migration(migration_id, operator)
        if not result.get("ok"):
            return result
        with store.edit(self.MODULE):
            migration = self._find(migration_id, "migration")
            migration["status"] = "已签发"
            migration["issued_by"] = operator
            migration["issued_at"] = now_text()
            return {
                "ok": True,
                "message": f"{operator} 已重验新版选区并直接签发迁入件 {migration['code']}",
                "migration": dict(migration),
                "final_location": result.get("final_location"),
            }

    # ------------------------------------------------------------- 发布单
    def _evaluate_publish(self, version_id: int) -> dict[str, Any]:
        rows = self._rows()
        migrations = [m for m in rows if m["kind"] == "migration" and m.get("target_version_id") == version_id]
        version = self.get_version(version_id)
        checks: list[dict[str, Any]] = []
        blockers: list[str] = []
        final_locations: list[dict[str, Any]] = []
        todo_assignees: list[str] = []

        if not migrations:
            blockers.append(
                "该新版没有任何迁入件：仅保存原报告摘录与签收证据，"
                "没有人核验现行段落，发布必须待核"
            )
        for m in migrations:
            todo_assignees.append(m.get("assignee") or "")
            reverify = m.get("reverify") or {}
            applied = m.get("applied") or {}
            ok = (
                m.get("status") in ("已迁入", "已签发")
                and reverify.get("status") == "已对应"
                and bool(applied.get("final_location"))
            )
            detail = {
                "migration_id": m["id"],
                "code": m["code"],
                "route": m.get("route"),
                "creator": m.get("creator"),
                "assignee": m.get("assignee"),
                "status": m.get("status"),
                "reverify_match": reverify.get("match"),
                "final_location": applied.get("final_location"),
                "ok": ok,
            }
            checks.append(detail)
            if not ok:
                if m.get("status") in ("待重验", "待核"):
                    blockers.append(
                        f"迁入件 {m['code']}（待办人 {m.get('assignee')}）尚未在新版重验选区并完成迁入"
                    )
                else:
                    blockers.append(f"迁入件 {m['code']} 状态为 {m.get('status')}，不满足发布条件")
            else:
                loc = applied["final_location"]
                # 复核改动确实在当前现行文本中。
                para = next(
                    (p for p in (version["paragraphs"] if version else [])
                     if p["index"] == loc.get("paragraph_index")),
                    None,
                )
                change = loc.get("change") or {}
                if para is None or change.get("to", "") not in para["text"] or change.get("from") in para["text"]:
                    blockers.append(f"迁入件 {m['code']} 的最终改动未在当前新版文本中复核到")
                    detail["ok"] = False
                else:
                    final_locations.append(loc)

        todo_assignee = next((a for a in todo_assignees if a), None)
        return {
            "checks": checks,
            "blockers": blockers,
            "final_locations": final_locations,
            "todo_assignee": todo_assignee,
            "can_publish": not blockers,
        }

    def create_publish_order(self, version_id: int, operator: str = "经办人") -> dict[str, Any]:
        version = self.get_version(version_id)
        if version is None:
            raise KeyError(f"合同版本 {version_id} 不存在")
        with store.edit(self.MODULE):
            rows = store.rows(self.MODULE)
            evaluation = self._evaluate_publish(version_id)
            order_id = self._next_id(rows)
            order = {
                "id": order_id,
                "kind": "publish_order",
                "code": self._code(rows, "publish_order", "PUB"),
                "title": f"发布单：{version['name']} {version['version_label']}",
                "version_id": version_id,
                "version_label": version["version_label"],
                "version_name": version["name"],
                "status": "待核" if evaluation["blockers"] else "可发布",
                "issuer": None,
                "created_by": operator,
                "todo_assignee": evaluation["todo_assignee"],
                "final_locations": evaluation["final_locations"],
                "checks": evaluation["checks"],
                "blockers": evaluation["blockers"],
                "last_attempt_by": None,
                "last_attempt_at": None,
                "published_at": None,
                "created_at": now_text(),
            }
            rows.append(order)
            return {"ok": True, "order": dict(order), "evaluation": evaluation}

    def list_publish_orders(self) -> list[dict[str, Any]]:
        return sorted(
            (r for r in self._rows() if r["kind"] == "publish_order"),
            key=lambda r: r["id"],
            reverse=True,
        )

    def get_publish_order(self, order_id: int) -> dict[str, Any] | None:
        order = self._find(order_id, "publish_order")
        return dict(order) if order else None

    def attempt_publish(self, order_id: int, operator: str) -> dict[str, Any]:
        operator = (operator or "").strip() or "签发人"
        with store.edit(self.MODULE):
            order = self._find(order_id, "publish_order")
            if order is None:
                raise KeyError(f"发布单 {order_id} 不存在")
            evaluation = self._evaluate_publish(order["version_id"])
            order["checks"] = evaluation["checks"]
            order["blockers"] = evaluation["blockers"]
            order["todo_assignee"] = evaluation["todo_assignee"]
            order["final_locations"] = evaluation["final_locations"]
            order["last_attempt_by"] = operator
            order["last_attempt_at"] = now_text()
            if evaluation["blockers"]:
                order["status"] = "待核"
                return {
                    "ok": True,
                    "published": False,
                    "message": "发布核验未通过，发布单保持待核：" + "；".join(evaluation["blockers"]),
                    "order": dict(order),
                }
            order["status"] = "已发布"
            order["issuer"] = operator
            order["published_at"] = now_text()
            return {
                "ok": True,
                "published": True,
                "message": f"发布单 {order['code']} 已由 {operator} 签发发布",
                "order": dict(order),
            }

    # ------------------------------------------------------------- CSV 导出
    def excerpts_csv(self) -> str:
        import csv
        import io

        reports = {r["id"]: r for r in self.list_reports()}
        output = io.StringIO()
        output.write("﻿")
        writer = csv.writer(output, lineterminator="\n")
        writer.writerow(["摘录编号", "报告编号", "段落", "锚点", "标记摘录（与列表/复制同文同序）",
                         "签收人", "签收时间", "关联修订单", "修订单状态"])
        apps_by_excerpt = {
            a.get("excerpt_id"): a for a in self.list_applications() if a.get("excerpt_id")
        }
        for e in self.list_excerpts():
            app = apps_by_excerpt.get(e["id"])
            marker = e["marked_text"]
            if marker.startswith(("=", "+", "-", "@")):
                marker = "'" + marker
            writer.writerow([
                e["code"],
                reports.get(e["report_id"], {}).get("code", e["report_id"]),
                f"第{e['paragraph_index'] + 1}段",
                (app or {}).get("anchor", {}).get("token", ""),
                marker,
                e.get("signed_by") or "",
                e.get("signed_at") or "",
                (app or {}).get("code", ""),
                (app or {}).get("status", ""),
            ])
        return output.getvalue()

    # ------------------------------------------------------------- 示例场景
    def load_sample_scenario(self, operator: str = "经办人") -> dict[str, Any]:
        """载入“两段都含三日、第二处改五日”的对照样例（含尖括号/实体/标签文字）。"""
        original = (
            "第一条 付款期限：甲方应于合同签订后三日内支付首期款项，逾期按日计违约金。\n"
            "第二条 验收整改：乙方应在验收合格后三日内完成整改并书面回复；"
            "合同原本写下的尖括号 <整改标签>、实体 &amp; 与普通标签示例 <p> 只能作为文字。"
        )
        revised = (
            "第一条 付款期限：甲方应于合同签订后三日内支付首期款项，逾期按日计违约金。\n"
            "第二条 验收整改：乙方应在验收合格后五日内完成整改并书面回复；"
            "合同原本写下的尖括号 <整改标签>、实体 &amp; 与普通标签示例 <p> 只能作为文字。"
        )
        report = self.create_report_from_texts(
            original,
            revised,
            name="两段三日对照合同（第二处三日改五日）",
            operator=operator,
            original_name="两段三日合同·原合同",
            revised_name="两段三日合同·对照新稿",
        )
        return {"ok": True, "message": "示例对照已载入，可在预览中圈选第二处“三日”", "report": report}
