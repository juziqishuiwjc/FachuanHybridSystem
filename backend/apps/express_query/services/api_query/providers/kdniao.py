"""快递鸟「快递查询」接口（RequestType=8002）。

需要先在 https://www.kdniao.com 注册，取得 EBusinessID 与 ApiKey，
配置到 ``KDNIAO_EBUSINESS_ID`` / ``KDNIAO_API_KEY``，并在控制台开通
「快递查询（8002）」服务。

接口：``POST https://api.kdniao.com/api/dist``
- RequestType=8002
- RequestData={"ShipperCode":"EMS","LogisticCode":"...","CustomerName":""}
- DataSign = base64(md5_hex(RequestData + ApiKey))
返回：``{"Success": true, "State": "3", "Traces": [{"AcceptTime","AcceptStation","Location"}]}``
其中 Traces 按时间**正序**返回（最早在前），本客户端统一转成倒序。
"""

from __future__ import annotations

import base64
import hashlib
import json
import logging
import os
from typing import Any, Final

import httpx

from apps.express_query.models import ExpressCarrierType

from .base import ExpressQueryError, build_result, normalize_track

logger = logging.getLogger("apps.express_query")

QUERY_URL: Final[str] = "https://api.kdniao.com/api/dist"
REQUEST_TYPE: Final[str] = "8002"

SHIPPER_CODES: Final[dict[str, str]] = {
    ExpressCarrierType.EMS: "EMS",
    ExpressCarrierType.SF: "SF",
}

# 快递鸟 State → 统一状态
_STATE_MAP: Final[dict[str, str]] = {
    "0": "pending",
    "1": "collected",
    "2": "in_transit",
    "3": "signed",
    "4": "exception",
    "5": "in_transit",
    "6": "in_transit",
}


def is_configured() -> bool:
    return bool(os.environ.get("KDNIAO_EBUSINESS_ID") and os.environ.get("KDNIAO_API_KEY"))


class KdniaoClient:
    """快递鸟即时查询客户端。"""

    def __init__(self, business_id: str, api_key: str, timeout: float = 15.0) -> None:
        self.business_id = business_id
        self.api_key = api_key
        self.timeout = timeout

    def query(self, carrier_type: str, tracking_number: str, phone: str = "") -> dict[str, Any]:
        shipper = SHIPPER_CODES.get(carrier_type)
        if not shipper:
            raise ExpressQueryError(f"接口查询暂不支持承运商：{carrier_type}（仅 EMS/顺丰）")

        request_data = json.dumps(
            {
                "ShipperCode": shipper,
                "LogisticCode": tracking_number,
                "CustomerName": phone,
            },
            ensure_ascii=False,
        )
        data_sign = base64.b64encode(
            hashlib.md5(f"{request_data}{self.api_key}".encode()).hexdigest().encode()
        ).decode()

        payload = {
            "RequestType": REQUEST_TYPE,
            "EBusinessID": self.business_id,
            "RequestData": request_data,
            "DataSign": data_sign,
            "DataType": "2",
        }

        try:
            with httpx.Client(timeout=self.timeout, follow_redirects=True) as client:
                resp = client.post(
                    QUERY_URL,
                    data=payload,
                    headers={"Content-Type": "application/x-www-form-urlencoded"},
                )
                resp.raise_for_status()
                data = resp.json()
        except httpx.HTTPError as exc:
            raise ExpressQueryError(f"查询接口请求失败：{exc}") from exc
        except ValueError as exc:
            raise ExpressQueryError("查询接口返回的不是有效 JSON") from exc

        # 8002 成功响应不带 Success 或带 Success=true；失败时 Success=false + Reason
        if data.get("Success") is False:
            reason = str(data.get("Reason") or "查询失败")
            raise ExpressQueryError(reason)

        traces = data.get("Traces") or []
        if not traces:
            raise ExpressQueryError("未查询到轨迹（单号可能有误，或快件尚未揽收）")

        # 快递鸟按时间正序返回，这里统一成倒序（最新在前）
        tracks = [
            normalize_track(
                time=str(item.get("AcceptTime") or ""),
                context=str(item.get("AcceptStation") or ""),
                location=str(item.get("Location") or ""),
            )
            for item in traces
            if item.get("AcceptStation")
        ]
        tracks.sort(key=lambda item: item["time"], reverse=True)
        if not tracks:
            raise ExpressQueryError("未查询到有效轨迹")

        return build_result(
            source="kdniao",
            carrier_type=carrier_type,
            tracking_number=tracking_number,
            state=_STATE_MAP.get(str(data.get("State") or ""), "unknown"),
            tracks=tracks,
        )
