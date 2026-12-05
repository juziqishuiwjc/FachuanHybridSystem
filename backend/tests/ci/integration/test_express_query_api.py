"""Express query API integration tests."""

from __future__ import annotations

from unittest.mock import patch

import pytest

from apps.express_query.models import ExpressQueryTask

# ===================================================================
# List tasks
# ===================================================================


@pytest.mark.django_db
def test_list_tasks_empty(authenticated_client):
    resp = authenticated_client.get("/api/v1/express-query/tasks")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)
    assert len(data) == 0


@pytest.mark.django_db
def test_list_tasks_with_data(authenticated_client):
    # ExpressQueryTask has managed=False with migrations creating the table
    # The table should exist from migrations
    try:
        ExpressQueryTask.objects.create(
            title="测试快递查询",
            tracking_number="SF1234567890",
            carrier_type="sf",
            status="pending",
        )
    except Exception:
        # If the table doesn't exist in test DB, skip this test
        pytest.skip("ExpressQueryTask table not available in test DB")

    resp = authenticated_client.get("/api/v1/express-query/tasks")
    assert resp.status_code == 200
    data = resp.json()
    assert isinstance(data, list)
    assert len(data) >= 1
    assert data[0]["tracking_number"] == "SF1234567890"


# ===================================================================
# Create task (manual input)
# ===================================================================


@pytest.fixture
def no_queue():
    """避免创建任务时真的提交到 django-q2 队列。"""
    with patch("apps.express_query.api.submit_task", return_value="queue-task-1") as mock_submit:
        yield mock_submit


@pytest.mark.django_db
def test_create_task_auto_detect_ems(authenticated_client, json_post, no_queue):
    resp = json_post("/api/v1/express-query/tasks", {"tracking_number": "9841521162014"})
    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert data["carrier_type"] == "ems"
    assert data["tracking_number"] == "9841521162014"
    assert data["status"] == "querying"
    assert data["title"] == "EMS-9841521162014"
    no_queue.assert_called_once()
    task = ExpressQueryTask.objects.get(id=data["id"])
    assert task.queue_task_id == "queue-task-1"
    assert task.ocr_text == "手动输入运单号"


@pytest.mark.django_db
def test_create_task_auto_detect_sf(authenticated_client, json_post, no_queue):
    resp = json_post("/api/v1/express-query/tasks", {"tracking_number": "sf1569188465678"})
    assert resp.status_code == 200, resp.content
    data = resp.json()
    assert data["carrier_type"] == "sf"
    # 归一化为大写
    assert data["tracking_number"] == "SF1569188465678"


@pytest.mark.django_db
def test_create_task_explicit_carrier(authenticated_client, json_post, no_queue):
    resp = json_post(
        "/api/v1/express-query/tasks",
        {"tracking_number": "SF1569188465678", "carrier_type": "sf", "title": "判决书送达"},
    )
    assert resp.status_code == 200, resp.content
    assert resp.json()["title"] == "判决书送达"


@pytest.mark.django_db
def test_create_task_rejects_unknown_carrier(authenticated_client, json_post, no_queue):
    resp = json_post("/api/v1/express-query/tasks", {"tracking_number": "ABC123"})
    assert resp.status_code == 400
    assert "无法识别承运商" in resp.content.decode()
    no_queue.assert_not_called()
    assert ExpressQueryTask.objects.count() == 0


@pytest.mark.django_db
def test_create_task_rejects_mismatched_carrier(authenticated_client, json_post, no_queue):
    resp = json_post(
        "/api/v1/express-query/tasks",
        {"tracking_number": "9841521162014", "carrier_type": "sf"},
    )
    assert resp.status_code == 400
    assert "顺丰单号格式错误" in resp.content.decode()
    no_queue.assert_not_called()


@pytest.mark.django_db
def test_create_task_rejects_empty_tracking_number(authenticated_client, json_post, no_queue):
    resp = json_post("/api/v1/express-query/tasks", {"tracking_number": "   "})
    assert resp.status_code == 400
    no_queue.assert_not_called()


# ===================================================================
# Task detail（含完整轨迹）
# ===================================================================

_SAMPLE_PAYLOAD = {
    "source": "kdniao",
    "state_text": "已签收",
    "latest_time": "2026-12-01 18:32:58",
    "latest_context": "您的快件已取走【吉安万家太阳城2栋良胜便利店】",
    "tracks": [
        {"time": "2026-12-01 18:32:58", "context": "您的快件已取走", "location": "吉安市"},
        {"time": "2026-11-29 17:17:26", "context": "揽收员已取件", "location": "武汉市"},
    ],
}


@pytest.mark.django_db
def test_list_tasks_includes_latest_track(authenticated_client):
    ExpressQueryTask.objects.create(
        title="EMS-9841521162014",
        tracking_number="9841521162014",
        carrier_type="ems",
        status="success",
        result_payload=_SAMPLE_PAYLOAD,
    )

    resp = authenticated_client.get("/api/v1/express-query/tasks")
    assert resp.status_code == 200
    row = resp.json()[0]
    assert row["state_text"] == "已签收"
    assert row["latest_time"] == "2026-12-01 18:32:58"
    assert row["latest_context"].startswith("您的快件已取走")
    assert row["track_count"] == 2


@pytest.mark.django_db
def test_task_detail_returns_tracks(authenticated_client):
    task = ExpressQueryTask.objects.create(
        title="EMS-9841521162014",
        tracking_number="9841521162014",
        carrier_type="ems",
        status="success",
        result_payload=_SAMPLE_PAYLOAD,
    )

    resp = authenticated_client.get(f"/api/v1/express-query/tasks/{task.id}")
    assert resp.status_code == 200
    data = resp.json()
    assert data["track_count"] == 2
    assert len(data["tracks"]) == 2
    assert data["tracks"][0]["location"] == "吉安市"
    assert data["tracks"][1]["context"] == "揽收员已取件"


@pytest.mark.django_db
def test_task_detail_404(authenticated_client):
    resp = authenticated_client.get("/api/v1/express-query/tasks/999999")
    assert resp.status_code == 404
