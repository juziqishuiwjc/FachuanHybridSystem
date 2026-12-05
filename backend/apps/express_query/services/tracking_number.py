"""运单号校验与承运商识别。

手动输入路径（后台工作台 / REST API）与 OCR 路径共用同一套正则，
避免两处口径不一致导致同一单号在两个入口得到不同承运商结论。
"""

from __future__ import annotations

import re
from typing import Final

from apps.express_query.models import ExpressCarrierType

# 顺丰：SF 开头 + 10~20 位数字（如 SF1569188465678）
SF_PATTERN: Final[re.Pattern[str]] = re.compile(r"(?<![A-Z0-9])SF\d{10,20}(?![A-Z0-9])", re.IGNORECASE)
# EMS：13 位纯数字（如 1313351023914）
EMS_PATTERN: Final[re.Pattern[str]] = re.compile(r"(?<!\d)\d{13}(?!\d)")

SF_HINT: Final[str] = "顺丰单号格式错误：应为 SF 开头 + 10~20 位数字（如 SF1569188465678）。"
EMS_HINT: Final[str] = "EMS 单号格式错误：应为 13 位纯数字（如 1313351023914）。"
CARRIER_HINT: Final[str] = "不支持的承运商，仅允许顺丰(SF)和EMS(EMS)。"


def normalize_tracking_number(raw: str) -> str:
    """归一化运单号：去空白并转大写（顺丰前缀大小写不敏感）。"""
    return raw.strip().upper()


def detect_carrier(tracking_number: str) -> str:
    """按单号格式识别承运商，无法识别时返回 unknown。"""
    value = normalize_tracking_number(tracking_number)
    if SF_PATTERN.match(value):
        return ExpressCarrierType.SF
    if EMS_PATTERN.match(value):
        return ExpressCarrierType.EMS
    return ExpressCarrierType.UNKNOWN


def validate_tracking_number(carrier_type: str, tracking_number: str) -> str:
    """校验承运商与运单号是否匹配。

    Returns:
        错误提示文案；校验通过返回空字符串。
    """
    value = normalize_tracking_number(tracking_number)
    if not value:
        return "请输入快递单号。"
    if carrier_type == ExpressCarrierType.SF:
        if not SF_PATTERN.match(value):
            return SF_HINT
    elif carrier_type == ExpressCarrierType.EMS:
        if not EMS_PATTERN.match(value):
            return EMS_HINT
    else:
        return CARRIER_HINT
    return ""
