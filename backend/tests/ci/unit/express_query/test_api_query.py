"""快递查询接口 provider 单测（快递鸟 / 快递100 官方）与轨迹 PDF 单测。"""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path
from typing import Any
from unittest.mock import MagicMock, patch

import httpx
import pytest

from apps.express_query.services.api_query import (
    ExpressQueryError,
    build_tracking_pdf,
    is_api_configured,
    query_tracking,
)

KONIAO_MOD = "apps.express_query.services.api_query.providers.kdniao"
KUAIDI100_MOD = "apps.express_query.services.api_query.providers.kuaidi100_official"


# ---------------------------------------------------------------------------
# helpers
# ---------------------------------------------------------------------------


def _mock_client(response: MagicMock) -> MagicMock:
    client = MagicMock()
    client.post.return_value = response
    client.get.return_value = response
    client.__enter__ = MagicMock(return_value=client)
    client.__exit__ = MagicMock(return_value=False)
    return client


def _response(payload: Any, *, json_error: bool = False) -> MagicMock:
    response = MagicMock()
    response.raise_for_status = MagicMock()
    if json_error:
        response.json = MagicMock(side_effect=ValueError("bad json"))
    else:
        response.json = MagicMock(return_value=payload)
    return response


KDNIAO_PAYLOAD = {
    "Success": True,
    "State": "3",
    "LogisticCode": "9841521162014",
    "ShipperCode": "EMS",
    "Traces": [
        {"AcceptTime": "2026-12-01 23:31:17", "AcceptStation": "快件已装车", "Location": "泰州市"},
        {"AcceptTime": "2026-12-02 00:30:53", "AcceptStation": "快件已从泰州分拨发出", "Location": "泰州市"},
    ],
}

KUAIDI100_PAYLOAD = {
    "status": "200",
    "state": "0",
    "data": [
        {"time": "2026-12-02 00:30:53", "context": "快件已从泰州分拨发出", "areaName": "泰州市"},
        {"time": "2026-12-01 23:31:17", "context": "快件已装车", "areaName": "泰州市"},
    ],
}


class TestKdniaoClient:
    def _client(self):
        from apps.express_query.services.api_query.providers.kdniao import KdniaoClient

        return KdniaoClient(business_id="biz-1", api_key="secret")

    def test_success_sorts_desc(self):
        with patch(f"{KONIAO_MOD}.httpx.Client", return_value=_mock_client(_response(KDNIAO_PAYLOAD))):
            result = self._client().query("ems", "9841521162014")

        assert result["source"] == "kdniao"
        assert result["state"] == "signed"
        assert result["state_text"] == "已签收"
        assert len(result["tracks"]) == 2
        # 快递鸟是正序返回，客户端要转成倒序
        assert result["tracks"][0]["time"] == "2026-12-02 00:30:53"
        assert result["latest_context"].startswith("快件已从泰州分拨发出")

    def test_payload_and_sign(self):
        mock = _mock_client(_response(KDNIAO_PAYLOAD))
        with patch(f"{KONIAO_MOD}.httpx.Client", return_value=mock):
            self._client().query("ems", "9841521162014")

        _, kwargs = mock.post.call_args
        payload = kwargs["data"]
        assert payload["RequestType"] == "8002"
        assert payload["EBusinessID"] == "biz-1"
        expected_sign = base64.b64encode(
            hashlib.md5(f"{payload['RequestData']}secret".encode()).hexdigest().encode()
        ).decode()
        assert payload["DataSign"] == expected_sign

    def test_sf_shipper_code(self):
        mock = _mock_client(_response(KDNIAO_PAYLOAD))
        with patch(f"{KONIAO_MOD}.httpx.Client", return_value=mock):
            self._client().query("sf", "SF1569188465678")

        _, kwargs = mock.post.call_args
        assert '"ShipperCode": "SF"' in kwargs["data"]["RequestData"]

    def test_success_without_success_field(self):
        """8002 成功响应可以不带 Success 字段。"""
        payload = {
            "EBusinessID": "biz-1",
            "ShipperCode": "EMS",
            "LogisticCode": "9841521162014",
            "State": "3",
            "Traces": [
                {"AcceptTime": "2026-11-29 17:17:26", "AcceptStation": "已取件", "Location": "武汉市"},
            ],
        }
        with patch(f"{KONIAO_MOD}.httpx.Client", return_value=_mock_client(_response(payload))):
            result = self._client().query("ems", "9841521162014")

        assert result["state"] == "signed"
        assert len(result["tracks"]) == 1

    def test_unsupported_carrier(self):
        with pytest.raises(ExpressQueryError, match="暂不支持承运商"):
            self._client().query("unknown", "123")

    def test_success_false_raises_reason(self):
        payload = {"Success": False, "Reason": "单号格式错误"}
        with patch(f"{KONIAO_MOD}.httpx.Client", return_value=_mock_client(_response(payload))):
            with pytest.raises(ExpressQueryError, match="单号格式错误"):
                self._client().query("ems", "9841521162014")

    def test_empty_traces_raises(self):
        payload = {"Success": True, "Traces": []}
        with patch(f"{KONIAO_MOD}.httpx.Client", return_value=_mock_client(_response(payload))):
            with pytest.raises(ExpressQueryError, match="未查询到轨迹"):
                self._client().query("ems", "9841521162014")

    def test_http_error_raises(self):
        response = _response(KDNIAO_PAYLOAD)
        response.raise_for_status = MagicMock(side_effect=httpx.ConnectTimeout("timeout"))
        with patch(f"{KONIAO_MOD}.httpx.Client", return_value=_mock_client(response)):
            with pytest.raises(ExpressQueryError, match="请求失败"):
                self._client().query("ems", "9841521162014")

    def test_invalid_json_raises(self):
        with patch(f"{KONIAO_MOD}.httpx.Client", return_value=_mock_client(_response(None, json_error=True))):
            with pytest.raises(ExpressQueryError, match="不是有效 JSON"):
                self._client().query("ems", "9841521162014")


class TestKuaidi100OfficialClient:
    def _client(self):
        from apps.express_query.services.api_query.providers.kuaidi100_official import Kuaidi100OfficialClient

        return Kuaidi100OfficialClient(key="k", customer="c")

    def test_success(self):
        with patch(f"{KUAIDI100_MOD}.httpx.Client", return_value=_mock_client(_response(KUAIDI100_PAYLOAD))):
            result = self._client().query("ems", "9841521162014")

        assert result["source"] == "kuaidi100"
        assert result["state"] == "in_transit"
        assert len(result["tracks"]) == 2
        assert result["tracks"][0]["location"] == "泰州市"

    def test_sign_uppercase_md5(self):
        mock = _mock_client(_response(KUAIDI100_PAYLOAD))
        with patch(f"{KUAIDI100_MOD}.httpx.Client", return_value=mock):
            self._client().query("ems", "9841521162014")

        _, kwargs = mock.post.call_args
        payload = kwargs["data"]
        expected = hashlib.md5(f"{payload['param']}kc".encode()).hexdigest().upper()
        assert payload["sign"] == expected
        assert payload["customer"] == "c"

    def test_status_not_200_raises(self):
        payload = {"status": "500", "message": "查询无结果"}
        with patch(f"{KUAIDI100_MOD}.httpx.Client", return_value=_mock_client(_response(payload))):
            with pytest.raises(ExpressQueryError, match="查询无结果"):
                self._client().query("ems", "9841521162014")

    def test_empty_data_raises(self):
        payload = {"status": "200", "data": []}
        with patch(f"{KUAIDI100_MOD}.httpx.Client", return_value=_mock_client(_response(payload))):
            with pytest.raises(ExpressQueryError, match="未查询到轨迹"):
                self._client().query("ems", "9841521162014")

    def test_unsupported_carrier(self):
        with pytest.raises(ExpressQueryError, match="暂不支持承运商"):
            self._client().query("unknown", "123")


class TestProviderSelection:
    def test_not_configured_raises_hint(self, monkeypatch):
        for key in ("KDNIAO_EBUSINESS_ID", "KDNIAO_API_KEY", "KUAIDI100_KEY", "KUAIDI100_CUSTOMER"):
            monkeypatch.delenv(key, raising=False)
        assert is_api_configured() is False
        with pytest.raises(ExpressQueryError, match="未配置快递查询接口"):
            query_tracking("ems", "9841521162014")

    def test_kdniao_preferred_when_both_configured(self, monkeypatch):
        monkeypatch.setenv("KDNIAO_EBUSINESS_ID", "biz")
        monkeypatch.setenv("KDNIAO_API_KEY", "key")
        monkeypatch.setenv("KUAIDI100_KEY", "k")
        monkeypatch.setenv("KUAIDI100_CUSTOMER", "c")

        with patch(f"{KONIAO_MOD}.httpx.Client", return_value=_mock_client(_response(KDNIAO_PAYLOAD))):
            result = query_tracking("ems", "9841521162014")

        assert result["source"] == "kdniao"
        assert is_api_configured() is True

    def test_kuaidi100_used_when_only_it_configured(self, monkeypatch):
        monkeypatch.delenv("KDNIAO_EBUSINESS_ID", raising=False)
        monkeypatch.delenv("KDNIAO_API_KEY", raising=False)
        monkeypatch.setenv("KUAIDI100_KEY", "k")
        monkeypatch.setenv("KUAIDI100_CUSTOMER", "c")

        with patch(f"{KUAIDI100_MOD}.httpx.Client", return_value=_mock_client(_response(KUAIDI100_PAYLOAD))):
            result = query_tracking("ems", "9841521162014")

        assert result["source"] == "kuaidi100"


class TestBuildTrackingPdf:
    def test_writes_pdf_with_tracks(self, tmp_path: Path):
        result = {
            "carrier_type": "ems",
            "tracking_number": "9841521162014",
            "state_text": "已签收",
            "tracks": [
                {"time": "2026-12-02 00:30:53", "context": "快件已从【泰州分拨】发出", "location": "泰州市"},
                {"time": "2026-12-01 23:31:17", "context": "快件已装车", "location": "泰州市"},
            ],
        }
        output = tmp_path / "sub" / "tracking.pdf"
        path = build_tracking_pdf(result, output)

        assert path == output
        assert output.exists()
        assert output.stat().st_size > 1000
        assert output.read_bytes()[:5] == b"%PDF-"

    def test_long_context_wraps_and_paginates(self, tmp_path: Path):
        long_text = "快件运输中。" * 400
        result = {
            "carrier_type": "ems",
            "tracking_number": "9841521162014",
            "state_text": "",
            "tracks": [{"time": "2026-12-02 00:30:53", "context": long_text, "location": ""} for _ in range(5)],
        }
        output = tmp_path / "long.pdf"
        build_tracking_pdf(result, output)
        assert output.exists()
        assert output.stat().st_size > 3000
