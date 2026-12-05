"""快递轨迹查询：接口模式（官方 API）与官网页面模式（浏览器）。

- 接口模式：需配置快递鸟或快递100 官方密钥，纯 HTTP，无需登录/扫码。
- 页面模式：作者原始实现，Playwright 打开 EMS/顺丰官网，需人工扫码登录。
"""

from __future__ import annotations

from .pdf_builder import build_tracking_pdf
from .providers import ExpressQueryError, is_api_configured, query_tracking

__all__ = [
    "ExpressQueryError",
    "build_tracking_pdf",
    "is_api_configured",
    "query_tracking",
]
