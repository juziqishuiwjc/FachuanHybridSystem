"""轨迹查询接口的公共类型。"""

from __future__ import annotations

from typing import Any, Final

# 物流状态文案（各 provider 自行映射到这些值）
STATE_TEXT: Final[dict[str, str]] = {
    "pending": "待揽收",
    "collected": "已揽收",
    "in_transit": "运输中",
    "out_for_delivery": "派送中",
    "signed": "已签收",
    "failed": "派送失败",
    "returned": "退回",
    "exception": "异常",
    "unknown": "未知",
}


class ExpressQueryError(RuntimeError):
    """查询失败（单号不存在、接口限流、签名错误等）。"""


def normalize_track(time: str, context: str, location: str = "") -> dict[str, str]:
    return {"time": time, "context": context, "location": location}


def build_result(
    *,
    source: str,
    carrier_type: str,
    tracking_number: str,
    state: str,
    tracks: list[dict[str, str]],
) -> dict[str, Any]:
    """统一返回结构。tracks 按时间倒序，[0] 为最新。"""
    latest = tracks[0] if tracks else {"time": "", "context": "", "location": ""}
    return {
        "source": source,
        "carrier_type": carrier_type,
        "tracking_number": tracking_number,
        "state": state,
        "state_text": STATE_TEXT.get(state, STATE_TEXT["unknown"]),
        "latest_time": latest["time"],
        "latest_context": latest["context"],
        "tracks": tracks,
    }
