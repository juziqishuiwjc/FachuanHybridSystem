"""起诉状生成工作台（Admin 自定义页）。

律师选案件 → 填/改诉讼请求与事实理由 → LLM 生成 → 直接下载可立案的 docx。

与「要素式转换」不同，本页走开源仓自带的 B 链路（`apps.documents.services.generation`），
不依赖私有 plugins 子模块。
"""

from __future__ import annotations

import logging
from typing import Any

from django.contrib import admin, messages
from django.db.models import Q
from django.http import HttpRequest, HttpResponse
from django.shortcuts import render
from django.template.response import TemplateResponse

logger = logging.getLogger("apps.documents.admin")

TEMPLATE = "admin/documents/litigation_generate.html"

# 表单字段 → 该字段在（重新）渲染表单时的默认来源
_FORM_FIELDS = ("cause_of_action", "plaintiff", "defendant", "litigation_request", "facts_and_reasons")


def _get_party_names(case_id: int) -> dict[str, str]:
    """取案件的原告/被告姓名（多个用「、」连接）。"""
    from apps.cases.models import CaseParty
    from apps.core.models.enums import LegalStatus

    names: dict[str, str] = {"plaintiff": "", "defendant": ""}
    mapping = {"plaintiff": LegalStatus.PLAINTIFF, "defendant": LegalStatus.DEFENDANT}
    for key, status in mapping.items():
        parties = (
            CaseParty.objects.filter(case_id=case_id, legal_status=status)
            .select_related("client")
            .order_by("id")
        )
        names[key] = "、".join(p.client.name for p in parties if p.client and p.client.name)
    return names


def _get_case_meta(case_id: int) -> dict[str, str]:
    """取案件的案由、当事人、审理机构，用于表单预填与页面提示。"""
    from apps.cases.models import Case
    from apps.core.models.enums import AuthorityType

    case = Case.objects.filter(pk=case_id).first()
    if case is None:
        return {}

    court = ""
    for authority in case.supervising_authorities.all():
        if authority.authority_type == AuthorityType.TRIAL and authority.name:
            court = authority.name
            break

    parties = _get_party_names(case_id)
    return {
        "case_name": case.name or "",
        "cause_of_action": case.cause_of_action or "",
        "court": court,
        **parties,
    }


def _list_cases() -> list[dict[str, Any]]:
    from apps.cases.models import Case

    return [
        {"id": case.id, "name": case.name, "cause_of_action": case.cause_of_action}
        for case in Case.objects.order_by("-id").only("id", "name", "cause_of_action")
    ]


def _render_form(
    request: HttpRequest,
    *,
    case_id: int | None,
    values: dict[str, str] | None = None,
) -> TemplateResponse:
    cases = _list_cases()
    meta = _get_case_meta(case_id) if case_id else {}

    form_values = {
        "cause_of_action": meta.get("cause_of_action", ""),
        "plaintiff": meta.get("plaintiff", ""),
        "defendant": meta.get("defendant", ""),
        "litigation_request": "",
        "facts_and_reasons": "",
    }
    if values:
        form_values.update({key: values.get(key, "") for key in _FORM_FIELDS})

    context: dict[str, Any] = {
        **admin.site.each_context(request),
        "title": "起诉状生成",
        "cases": cases,
        "case_id": case_id,
        "case_meta": meta,
        "form_values": form_values,
    }
    return render(request, TEMPLATE, context)  # type: ignore[return-value]


def litigation_generate_view(request: HttpRequest) -> HttpResponse:
    """GET 渲染表单；POST 生成并下载起诉状 docx。"""
    from apps.documents.services.generation.litigation_generation_service import (
        LitigationGenerationService,
    )

    case_id_raw = (request.POST.get("case_id") or request.GET.get("case_id") or "").strip()
    case_id: int | None = int(case_id_raw) if case_id_raw.isdigit() else None

    if request.method != "POST":
        if case_id is None:
            cases = _list_cases()
            case_id = int(cases[0]["id"]) if cases else None
        return _render_form(request, case_id=case_id)

    submitted = {key: str(request.POST.get(key) or "").strip() for key in _FORM_FIELDS}
    use_llm = request.POST.get("use_llm") in ("on", "1", "true")

    if case_id is None:
        messages.error(request, "请先选择案件")
        return _render_form(request, case_id=None, values=submitted)

    service = LitigationGenerationService()
    try:
        filename, doc_bytes = service.generate_complaint_document_from_facts(
            case_id=case_id,
            case_data=submitted,
            use_llm=use_llm,
        )
    except Exception as exc:  # ValidationException / NotFoundError / LLM 异常
        logger.exception("起诉状生成失败: case_id=%s", case_id)
        messages.error(request, f"生成失败：{exc}")
        return _render_form(request, case_id=case_id, values=submitted)

    # 案由为空时回填到案件，便于下次预览与归档
    from apps.cases.models import Case

    Case.objects.filter(pk=case_id).filter(Q(cause_of_action__isnull=True) | Q(cause_of_action="")).update(
        cause_of_action=submitted["cause_of_action"]
    )

    from apps.documents.api.download_response_factory import build_download_response

    logger.info("起诉状生成成功(admin 工作台): case_id=%s, filename=%s", case_id, filename)
    return build_download_response(
        content=doc_bytes,
        filename=filename,
        content_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    )
