"""快递查询 API"""

from __future__ import annotations

from typing import Any

from django.http import HttpRequest
from ninja import Router, Schema
from ninja.errors import HttpError

from apps.core.security.auth import JWTOrSessionAuth
from apps.core.tasking import submit_task
from apps.express_query.models import ExpressCarrierType, ExpressQueryTask, ExpressQueryTaskStatus
from apps.express_query.services.tracking_number import (
    detect_carrier,
    normalize_tracking_number,
    validate_tracking_number,
)

router = Router(auth=JWTOrSessionAuth())


class ExpressTrackOut(Schema):
    time: str = ""
    context: str = ""
    location: str = ""


class ExpressQueryTaskOut(Schema):
    id: int
    title: str
    status: str
    carrier_type: str
    tracking_number: str
    result_pdf: str | None = None
    state_text: str = ""
    latest_time: str = ""
    latest_context: str = ""
    track_count: int = 0
    created_at: Any
    updated_at: Any


class ExpressQueryTaskDetailOut(ExpressQueryTaskOut):
    tracks: list[ExpressTrackOut] = []


class ExpressQueryTaskIn(Schema):
    """创建手动查询任务的入参。

    carrier_type 留空或传 ``auto`` 时按单号格式自动识别承运商。
    """

    tracking_number: str
    carrier_type: str | None = None
    title: str = ""


def _serialize_task(task: ExpressQueryTask) -> dict[str, Any]:
    """把 result_payload 里的轨迹摘要平铺到列表字段，供前端直接展示。"""
    payload = task.result_payload or {}
    tracks = payload.get("tracks") or []
    return {
        "id": task.id,
        "title": task.title,
        "status": task.status,
        "carrier_type": task.carrier_type,
        "tracking_number": task.tracking_number,
        "result_pdf": task.result_pdf.name if task.result_pdf else None,
        "state_text": str(payload.get("state_text") or ""),
        "latest_time": str(payload.get("latest_time") or ""),
        "latest_context": str(payload.get("latest_context") or ""),
        "track_count": len(tracks),
        "created_at": task.created_at,
        "updated_at": task.updated_at,
    }


@router.get("/tasks", response=list[ExpressQueryTaskOut])
def list_tasks(request: HttpRequest) -> Any:  # pragma: no cover
    """获取快递查询任务列表"""
    tasks = ExpressQueryTask.objects.all().order_by("-created_at")[:200]
    return [_serialize_task(task) for task in tasks]


@router.get("/tasks/{task_id}", response=ExpressQueryTaskDetailOut)
def get_task(request: HttpRequest, task_id: int) -> Any:  # pragma: no cover
    """获取单个任务详情（含完整轨迹列表）"""
    try:
        task = ExpressQueryTask.objects.get(id=task_id)
    except ExpressQueryTask.DoesNotExist:
        raise HttpError(404, "任务不存在") from None

    payload = task.result_payload or {}
    return {
        **_serialize_task(task),
        "tracks": payload.get("tracks") or [],
    }


@router.post("/tasks", response=ExpressQueryTaskOut)
def create_task(request: HttpRequest, payload: ExpressQueryTaskIn) -> Any:  # pragma: no cover
    """创建快递查询任务（手动输入运单号，跳过 OCR）"""
    tracking_number = normalize_tracking_number(payload.tracking_number)
    carrier_type = (payload.carrier_type or "").strip().lower()

    if not carrier_type or carrier_type == "auto":
        carrier_type = detect_carrier(tracking_number)
    if carrier_type == ExpressCarrierType.UNKNOWN:
        raise HttpError(400, "无法识别承运商：仅支持顺丰（SF 开头 + 10~20 位数字）或 EMS（13 位数字）")

    error = validate_tracking_number(carrier_type, tracking_number)
    if error:
        raise HttpError(400, error)

    task = ExpressQueryTask(title=payload.title.strip() or f"{carrier_type.upper()}-{tracking_number}")
    if request.user.is_authenticated:
        task.created_by = request.user
    task.carrier_type = carrier_type
    task.tracking_number = tracking_number
    task.ocr_text = "手动输入运单号"
    task.status = ExpressQueryTaskStatus.QUERYING
    task.save()

    queue_task_id = str(submit_task("apps.express_query.tasks.execute_manual_express_query_task", task.id))
    task.queue_task_id = queue_task_id
    task.save(update_fields=["queue_task_id", "updated_at"])

    return _serialize_task(task)
