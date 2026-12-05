"""选一个已配置的查询 provider。

优先级：快递鸟（KDNIAO_*）> 快递100 官方（KUAIDI100_*）。
都没配置时抛 :class:`ExpressQueryError`，由调用方决定回落到浏览器模式或直接报错。
"""

from __future__ import annotations

import logging

from .base import ExpressQueryError
from .kdniao import KdniaoClient, is_configured as kdniao_configured
from .kuaidi100_official import Kuaidi100OfficialClient
from .kuaidi100_official import is_configured as kuaidi100_configured

logger = logging.getLogger("apps.express_query")

_NOT_CONFIGURED_HINT = (
    "未配置快递查询接口。请在 .env 配置快递鸟（KDNIAO_EBUSINESS_ID / KDNIAO_API_KEY）"
    "或快递100 官方（KUAIDI100_KEY / KUAIDI100_CUSTOMER）；"
    "若想用官网页面查询，把 EXPRESS_QUERY_BACKEND 设为 browser。"
)


def is_api_configured() -> bool:
    return kdniao_configured() or kuaidi100_configured()


def query_tracking(carrier_type: str, tracking_number: str, phone: str = "") -> dict:
    """用第一个已配置的 provider 查询轨迹。

    Raises:
        ExpressQueryError: 未配置任何 provider，或 provider 查询失败。
    """
    if kdniao_configured():
        from os import environ

        client = KdniaoClient(
            business_id=environ["KDNIAO_EBUSINESS_ID"],
            api_key=environ["KDNIAO_API_KEY"],
        )
        return client.query(carrier_type, tracking_number, phone)

    if kuaidi100_configured():
        from os import environ

        client = Kuaidi100OfficialClient(
            key=environ["KUAIDI100_KEY"],
            customer=environ["KUAIDI100_CUSTOMER"],
        )
        return client.query(carrier_type, tracking_number, phone)

    raise ExpressQueryError(_NOT_CONFIGURED_HINT)
