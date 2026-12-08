"""差异摘录签收与修订迁入工作流接口。

路由前缀 ``/api/diff-workflow``，与通用资源路由 ``/api/{module}`` 分离，
并在路由汇总中优先注册，避免被动态模块路由抢先匹配。
"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Body, HTTPException
from fastapi.responses import Response

from app.services.diff_workflow import DiffWorkflowService

router = APIRouter(prefix="/api/diff-workflow", tags=["差异摘录与修订迁入"])

service = DiffWorkflowService()


def _payload(payload: dict[str, Any] | None) -> dict[str, Any]:
    return payload or {}


@router.get("/health")
def workflow_health() -> dict[str, Any]:
    return {"ok": True, "service": "diff-workflow"}


@router.get("/state")
def workflow_state() -> dict[str, Any]:
    return service.state()


@router.post("/reset")
def workflow_reset() -> dict[str, Any]:
    return service.reset()


@router.post("/sample")
def workflow_sample(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    return service.load_sample_scenario(operator=str(payload.get("operator") or "经办人"))


# ---------------------------------------------------------------- 合同版本
@router.get("/versions")
def list_versions() -> dict[str, Any]:
    return {"items": service.list_versions(), "total": len(service.list_versions())}


@router.post("/versions")
def create_version(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        version = service.register_version(
            str(payload.get("text") or ""),
            name=str(payload.get("name") or "未命名合同"),
            version_label=str(payload.get("version_label") or "V1"),
            role=str(payload.get("role") or "original"),
            operator=str(payload.get("operator") or "经办人"),
            derived_from=payload.get("derived_from"),
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True, "version": version}


@router.get("/versions/{version_id}")
def get_version(version_id: int) -> dict[str, Any]:
    version = service.get_version(version_id)
    if version is None:
        raise HTTPException(status_code=404, detail=f"合同版本 {version_id} 不存在")
    return version


# ---------------------------------------------------------------- 比对报告
@router.get("/reports")
def list_reports() -> dict[str, Any]:
    reports = service.list_reports()
    return {"items": reports, "total": len(reports)}


@router.post("/reports")
def create_report(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        if payload.get("original_text") is not None or payload.get("revised_text") is not None:
            report = service.create_report_from_texts(
                str(payload.get("original_text") or ""),
                str(payload.get("revised_text") or ""),
                name=payload.get("name"),
                operator=str(payload.get("operator") or "经办人"),
                original_name=str(payload.get("original_name") or "原合同"),
                revised_name=str(payload.get("revised_name") or "新合同"),
                regenerated_of=payload.get("regenerated_of"),
            )
        else:
            report = service.create_report(
                int(payload["original_version_id"]),
                int(payload["revised_version_id"]),
                name=payload.get("name"),
                operator=str(payload.get("operator") or "经办人"),
                regenerated_of=payload.get("regenerated_of"),
            )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return {"ok": True, "report": report}


@router.get("/reports/{report_id}")
def get_report(report_id: int) -> dict[str, Any]:
    report = service.get_report(report_id)
    if report is None:
        raise HTTPException(status_code=404, detail=f"比对报告 {report_id} 不存在")
    return report


# ---------------------------------------------------------------- 差异摘录
@router.get("/excerpts")
def list_excerpts(report_id: int | None = None) -> dict[str, Any]:
    excerpts = service.list_excerpts(report_id)
    return {"items": excerpts, "total": len(excerpts)}


@router.get("/excerpts/export.csv")
def export_excerpts_csv() -> Response:
    csv_text = service.excerpts_csv()
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": 'attachment; filename="diff-excerpts.csv"'},
    )


@router.post("/excerpts/{excerpt_id}/sign")
def sign_excerpt(excerpt_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        result = service.sign_excerpt(
            excerpt_id,
            operator=str(payload.get("operator") or "经办人"),
            remark=str(payload.get("remark") or ""),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    return result


# ---------------------------------------------------------------- 修订申请
@router.get("/applications")
def list_applications() -> dict[str, Any]:
    apps = service.list_applications()
    return {"items": apps, "total": len(apps)}


@router.post("/applications")
def create_application(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        result = service.create_application(payload)
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    # 重复受理等业务拒绝仍返回 200 + ok=false，与全站动作契约一致。
    return result


@router.get("/applications/{app_id}")
def get_application(app_id: int) -> dict[str, Any]:
    app = service.get_application(app_id)
    if app is None:
        raise HTTPException(status_code=404, detail=f"修订单 {app_id} 不存在")
    return app


@router.post("/applications/{app_id}/accept")
def accept_application(app_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        result = service.accept_application(
            app_id,
            operator=str(payload.get("operator") or "接单人"),
            mode=str(payload.get("mode") or "freeze"),
            version_id=payload.get("version_id"),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result


@router.post("/applications/{app_id}/verify-current")
def verify_application(app_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    version_id = payload.get("version_id")
    if version_id is None:
        raise HTTPException(status_code=422, detail="请选择用于核实的当前合同版本")
    try:
        result = service.verify_current(
            app_id, int(version_id), operator=str(payload.get("operator") or "核验人")
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    return result


@router.post("/applications/{app_id}/transfer")
def transfer_application(app_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        result = service.create_migration(
            app_id,
            int(payload["target_version_id"]),
            operator=str(payload.get("operator") or "甲"),
            assignee=str(payload.get("assignee") or payload.get("to") or "乙"),
            route="transfer",
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result


# ---------------------------------------------------------------- 迁入件
@router.get("/migrations")
def list_migrations() -> dict[str, Any]:
    migrations = service.list_migrations()
    return {"items": migrations, "total": len(migrations)}


@router.post("/applications/{app_id}/migrations")
def create_migration(app_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        result = service.create_migration(
            app_id,
            int(payload["target_version_id"]),
            operator=str(payload.get("operator") or "甲"),
            assignee=str(payload.get("assignee") or "乙"),
            route=str(payload.get("route") or "approve"),
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return result


@router.get("/migrations/{migration_id}")
def get_migration(migration_id: int) -> dict[str, Any]:
    migration = service.get_migration(migration_id)
    if migration is None:
        raise HTTPException(status_code=404, detail=f"迁入件 {migration_id} 不存在")
    return migration


@router.post("/migrations/{migration_id}/reverify")
def reverify_migration(migration_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return service.reverify_migration(migration_id, str(payload.get("operator") or "经办人"))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc


@router.post("/migrations/{migration_id}/apply")
def apply_migration(migration_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return service.apply_migration(migration_id, str(payload.get("operator") or "经办人"))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc


@router.post("/migrations/{migration_id}/issue")
def issue_migration(migration_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return service.verify_and_issue_migration(
            migration_id, str(payload.get("operator") or "乙")
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc


# ---------------------------------------------------------------- 发布单
@router.get("/publish-orders")
def list_publish_orders() -> dict[str, Any]:
    orders = service.list_publish_orders()
    return {"items": orders, "total": len(orders)}


@router.post("/publish-orders")
def create_publish_order(payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return service.create_publish_order(
            int(payload["version_id"]), operator=str(payload.get("operator") or "经办人")
        )
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc


@router.get("/publish-orders/{order_id}")
def get_publish_order(order_id: int) -> dict[str, Any]:
    order = service.get_publish_order(order_id)
    if order is None:
        raise HTTPException(status_code=404, detail=f"发布单 {order_id} 不存在")
    return order


@router.post("/publish-orders/{order_id}/publish")
def attempt_publish(order_id: int, payload: dict[str, Any] = Body(default_factory=dict)) -> dict[str, Any]:
    try:
        return service.attempt_publish(order_id, str(payload.get("operator") or "签发人"))
    except KeyError as exc:
        raise HTTPException(status_code=404, detail=str(exc).strip("'")) from exc
