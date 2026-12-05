"""浏览器生命周期管理。

快递查询需要人工介入（EMS 扫码登录 / 点字验证码），因此浏览器窗口必须可见：

* ``EXPRESS_QUERY_CDP_URL`` 已配置 → CDP 模式：接管宿主机上已启动的 Chrome，
  窗口就在用户桌面上，可扫码、可点验证码。Docker 部署时用这个模式。
* 未配置 → 本地模式：拉起 CloakBrowser 有头浏览器（容器内由 Xvfb 提供虚拟显示）。
"""

from __future__ import annotations

import logging
import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from playwright.async_api import BrowserContext, Page

logger = logging.getLogger("apps.express_query")

# 模块级缓存：复用 BrowserContext 跨多次快递查询
_context: BrowserContext | None = None
_context_manager: object | None = None
_playwright: object | None = None
_cdp_mode: bool = False


@asynccontextmanager
async def _get_browser_context() -> AsyncIterator[tuple[Page, BrowserContext]]:  # pragma: no cover
    """通过 CloakBrowser 获取浏览器上下文（自动管理生命周期）。"""
    from apps.core.services.browser import create_browser_async

    async with create_browser_async("default") as (page, context):
        yield page, context


async def close_browser() -> None:  # pragma: no cover
    """关闭缓存的浏览器上下文。

    CDP 模式下宿主 Chrome 属于用户，只断开 Playwright 客户端，不关窗口。
    """
    global _context, _context_manager, _playwright, _cdp_mode

    if _context is not None and not _cdp_mode:
        try:
            await _context.close()
        except Exception:
            pass
    _context = None

    if _context_manager is not None:
        try:
            await _context_manager.__aexit__(None, None, None)  # type: ignore[attr-defined]
        except Exception:
            pass
    _context_manager = None

    if _playwright is not None:
        try:
            await _playwright.stop()  # type: ignore[attr-defined]
        except Exception:
            pass
    _playwright = None
    _cdp_mode = False
    logger.info("Browser closed")


async def disconnect_playwright() -> None:  # pragma: no cover
    """断开 Playwright 连接（兼容旧接口）。"""
    await close_browser()


def _cdp_url() -> str:
    """读取配置的 CDP 地址（宿主机 Chrome）。"""
    return (os.environ.get("EXPRESS_QUERY_CDP_URL") or "").strip()


async def _connect_cdp(cdp_url: str) -> BrowserContext:
    """连接宿主机上已启动的 Chrome，返回其浏览器上下文。

    只断开 Playwright 客户端，不关闭用户的 Chrome。
    """
    global _playwright

    from playwright.async_api import async_playwright

    playwright = await async_playwright().start()
    _playwright = playwright
    browser = await playwright.chromium.connect_over_cdp(cdp_url)
    contexts = browser.contexts
    context = contexts[0] if contexts else await browser.new_context()
    context.set_default_timeout(30000)
    context.set_default_navigation_timeout(30000)
    logger.info("已通过 CDP 连接宿主 Chrome: %s", cdp_url)
    return context


async def ensure_browser() -> BrowserContext:  # pragma: no cover
    """
    获取可用的浏览器上下文。

    策略：优先连接宿主机可见 Chrome（EXPRESS_QUERY_CDP_URL），
    否则本地拉起 CloakBrowser 有头浏览器。
    """
    global _context, _context_manager, _cdp_mode

    # 复用现有上下文
    if _context is not None:
        try:
            page = await _context.new_page()
            await page.evaluate("1+1")
            await page.close()
            return _context
        except Exception:
            _context = None

    cdp_url = _cdp_url()
    if cdp_url:
        from apps.core.services.browser.chrome_process import is_cdp_ready

        host, port = _split_cdp_url(cdp_url)
        if not is_cdp_ready(port, host):
            raise RuntimeError(
                f"EXPRESS_QUERY_CDP_URL 指向的 CDP 端点不可用：{cdp_url}。"
                "请先在宿主机启动快递查询专用 Chrome（backend/scripts/start_express_cdp.py）。"
            )
        _context = await _connect_cdp(cdp_url)
        _cdp_mode = True
    else:
        from apps.core.services.browser import create_browser_async

        cm = create_browser_async("default", headless=False)
        page, context = await cm.__aenter__()
        _context = context
        _cdp_mode = False
        # 保存 context_manager 以便后续清理
        global _context_manager
        _context_manager = cm
        logger.info("Browser launched via CloakBrowser")

    return _context


def _split_cdp_url(cdp_url: str) -> tuple[str, int]:
    """拆分 CDP 地址为主机与端口。"""
    from urllib.parse import urlparse

    parsed = urlparse(cdp_url if "//" in cdp_url else f"http://{cdp_url}")
    host = parsed.hostname or "127.0.0.1"
    port = parsed.port or (443 if parsed.scheme == "https" else 9222)
    return host, port
