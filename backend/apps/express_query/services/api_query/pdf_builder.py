"""把轨迹 JSON 渲染成可打印/可归档的 PDF。

用 reportlab 内置 CJK 字体 STSong-Light（无需外部字体文件，容器内也能正常出中文）。
"""

from __future__ import annotations

import logging
from datetime import datetime
from pathlib import Path
from typing import Any, Final

from reportlab.lib.pagesizes import A4
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfgen import canvas

logger = logging.getLogger("apps.express_query")

FONT_NAME: Final[str] = "STSong-Light"
PAGE_WIDTH, PAGE_HEIGHT = A4
MARGIN_X: Final[float] = 48.0
MARGIN_TOP: Final[float] = 56.0
MARGIN_BOTTOM: Final[float] = 48.0
LINE_GAP: Final[float] = 6.0

CARRIER_LABELS: Final[dict[str, str]] = {"ems": "EMS", "sf": "顺丰速运"}
SOURCE_LABELS: Final[dict[str, str]] = {
    "kdniao": "快递鸟",
    "kuaidi100": "快递100",
}


def _ensure_font() -> None:
    """注册中文字体（幂等）。"""
    try:
        pdfmetrics.getFont(FONT_NAME)
    except KeyError:
        pdfmetrics.registerFont(UnicodeCIDFont(FONT_NAME))


def _wrap(text: str, font_size: float, max_width: float) -> list[str]:
    """按字符宽度折行（中文逐字，英文按词尽量不切断）。"""
    lines: list[str] = []
    current = ""
    for char in text:
        candidate = current + char
        if pdfmetrics.stringWidth(candidate, FONT_NAME, font_size) <= max_width:
            current = candidate
            continue
        if current:
            lines.append(current)
        current = char
    if current:
        lines.append(current)
    return lines or [""]


def build_tracking_pdf(result: dict[str, Any], output_path: Path) -> Path:  # pragma: no cover
    """生成轨迹 PDF，返回写入的路径。"""
    _ensure_font()
    output_path.parent.mkdir(parents=True, exist_ok=True)

    carrier = CARRIER_LABELS.get(str(result.get("carrier_type") or ""), str(result.get("carrier_type") or "-"))
    tracking_number = str(result.get("tracking_number") or "-")
    state_text = str(result.get("state_text") or "")
    tracks: list[dict[str, str]] = list(result.get("tracks") or [])

    pdf = canvas.Canvas(str(output_path), pagesize=A4)
    pdf.setTitle(f"快递轨迹 {tracking_number}")
    y = PAGE_HEIGHT - MARGIN_TOP

    def new_page_if_needed(required_height: float) -> None:
        nonlocal y
        if y - required_height < MARGIN_BOTTOM:
            pdf.showPage()
            _ensure_font()
            y = PAGE_HEIGHT - MARGIN_TOP

    # ---- 标题 ----
    pdf.setFont(FONT_NAME, 17)
    pdf.drawString(MARGIN_X, y, "快递轨迹查询结果")
    y -= 26

    # ---- 基本信息 ----
    pdf.setFont(FONT_NAME, 11)
    meta_lines = [
        f"承运商：{carrier}",
        f"运单号：{tracking_number}",
        f"当前状态：{state_text or '（未标注）'}",
        f"轨迹条数：{len(tracks)}",
        f"查询时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
    ]
    for line in meta_lines:
        pdf.drawString(MARGIN_X, y, line)
        y -= 17

    y -= 6
    pdf.setLineWidth(0.8)
    pdf.line(MARGIN_X, y, PAGE_WIDTH - MARGIN_X, y)
    y -= 22

    # ---- 轨迹明细 ----
    max_width = PAGE_WIDTH - MARGIN_X * 2
    pdf.setFont(FONT_NAME, 11)
    for index, track in enumerate(tracks):
        time_text = track.get("time") or ""
        location = track.get("location") or ""
        context = track.get("context") or ""

        head = f"{len(tracks) - index}. {time_text}" + (f"  【{location}】" if location else "")
        new_page_if_needed(18 + 16)
        pdf.setFont(FONT_NAME, 10.5)
        pdf.drawString(MARGIN_X, y, head)
        y -= 15

        pdf.setFont(FONT_NAME, 10)
        for line in _wrap(context, 10, max_width - 14):
            new_page_if_needed(14)
            pdf.drawString(MARGIN_X + 14, y, line)
            y -= 13
        y -= LINE_GAP

    # ---- 页脚 ----
    if y < MARGIN_BOTTOM + 30:
        pdf.showPage()
        _ensure_font()
        y = PAGE_HEIGHT - MARGIN_TOP
    y -= 8
    pdf.setFont(FONT_NAME, 8.5)
    source_label = SOURCE_LABELS.get(str(result.get("source") or ""), str(result.get("source") or ""))
    source_text = f"数据来源：{source_label}；" if source_label else ""
    pdf.drawString(
        MARGIN_X,
        y,
        f"{source_text}本页为查询时点快照，不替代公证件。",
    )

    pdf.save()
    logger.info("轨迹 PDF 已生成: %s", output_path)
    return output_path
