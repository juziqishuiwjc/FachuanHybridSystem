"""快递100 开放平台（官方签名接口）。

需要先在 https://api.kuaidi100.com 注册并实名，取得 key 与 customer，
配置到 ``KUAIDI100_KEY`` / ``KUAIDI100_CUSTOMER``。

接口：``POST https://poll.kuaidi100.com/poll/query.do``
- param: 查询参数 JSON 字符串（com / num / phone）
- customer: 授权码
- sign: MD5(param + key + customer)，大写
返回：``{"status": "200", "state": "0", "data": [{"time","context","location"}]}``
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from typing import Any, Final

import httpx

from apps.express_query.models import ExpressCarrierType

from .base import ExpressQueryError, build_result, normalize_track

logger = logging.getLogger("apps.express_query")

POLL_URL: Final[str] = "https://poll.kuaidi100.com/poll/query.do"

CARRIER_CODES: Final[dict[str, str]] = {
    ExpressCarrierType.EMS: "ems",
    ExpressCarrierType.SF: "shunfeng",
}

# 快递100 state → 统一状态
_STATE_MAP: Final[dict[str, str]] = {
    "0": "in_transit",
    "1": "collected",
    "2": "exception",
    "3": "signed",
    "4": "returned",
    "5": "out_for_delivery",
    "6": "returned",
    "7": "in_transit",
    "8": "in_transit",
    "14": "failed",
}


def is_configured() -> bool:
    return bool(os.environ.get("KUAIDI100_KEY") and os.environ.get("KUAIDI100_CUSTOMER"))


class Kuaidi100OfficialClient:
    """官方签名接口客户端。"""

    def __init__(self, key: str, customer: str, timeout: float = 15.0) -> None:
        self.key = key
        self.customer = customer
        self.timeout = timeout

    def query(self, carrier_type: str, tracking_number: str, phone: str = "") -> dict[str, Any]:
        com = CARRIER_CODES.get(carrier_type)
        if not com:
            raise ExpressQueryError(f"接口查询暂不支持承运商：{carrier_type}（仅 EMS/顺丰）")

        param = json.dumps(
            {"com": com, "num": tracking_number, "phone": phone, "resultv2": "1"},
            ensure_ascii=False,
        )
        sign = hashlib.md5(f"{param}{self.key}{self.customer}".encode()).hexdigest().upper()
        payload = {"param": param, "customer": self.customer, "sign": sign}

        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                resp = client.post(
                    POLL_URL,
                    data=payload,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPError as exc:
            raise ExpressQueryError(f"查询接口请求失败：{exc}") from exc
        except ValueError as exc:
            raise ExpressQueryError("查询接口返回的不是有效 JSON") from exc

        status = str(data.get("status") or "")
        message = str(data.get("message") or "")
        tracks_raw = data.get("data") or []
        if status != "200":
            raise ExpressQueryError(message or f"查询失败（接口状态 {status}）")
        if not tracks_raw:
            raise ExpressQueryError("未查询到轨迹（单号可能有误，或快件尚未揽收）")

        tracks = [
            normalize_track(
                time=str(item.get("time") or ""),
                context=str(item.get("context") or ""),
                location=str(item.get("areaName") or item.get("location") or ""),
            )
            for item in tracks_raw
            if item.get("context")
        ]
        if not tracks:
            raise ExpressQueryError("未查询到有效轨迹")

        return build_result(
            source="kuaidi100",
            carrier_type=carrier_type,
            tracking_number=tracking_number,
            state=_STATE_MAP.get(str(data.get("state") or ""), "unknown"),
            tracks=tracks,
        )
