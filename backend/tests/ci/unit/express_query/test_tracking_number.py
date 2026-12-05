"""运单号校验与承运商识别单测。"""

from __future__ import annotations

from apps.express_query.models import ExpressCarrierType
from apps.express_query.services.tracking_number import (
    detect_carrier,
    normalize_tracking_number,
    validate_tracking_number,
)


class TestNormalize:
    def test_strips_and_uppercases(self):
        assert normalize_tracking_number("  sf1569188465678 ") == "SF1569188465678"

    def test_keeps_digits(self):
        assert normalize_tracking_number(" 9841521162014 ") == "9841521162014"


class TestDetectCarrier:
    def test_ems_thirteen_digits(self):
        assert detect_carrier("9841521162014") == ExpressCarrierType.EMS

    def test_sf_prefix(self):
        assert detect_carrier("SF1569188465678") == ExpressCarrierType.SF

    def test_sf_lowercase(self):
        assert detect_carrier("sf1569188465678") == ExpressCarrierType.SF

    def test_twelve_digits_is_unknown(self):
        assert detect_carrier("984152116201") == ExpressCarrierType.UNKNOWN

    def test_fourteen_digits_is_unknown(self):
        assert detect_carrier("98415211620145") == ExpressCarrierType.UNKNOWN

    def test_sf_too_short_is_unknown(self):
        assert detect_carrier("SF12345") == ExpressCarrierType.UNKNOWN

    def test_empty_is_unknown(self):
        assert detect_carrier("") == ExpressCarrierType.UNKNOWN

    def test_sf_embedded_in_longer_token_not_matched(self):
        assert detect_carrier("XSF1569188465678Y") == ExpressCarrierType.UNKNOWN


class TestValidate:
    def test_valid_ems(self):
        assert validate_tracking_number(ExpressCarrierType.EMS, "9841521162014") == ""

    def test_valid_sf(self):
        assert validate_tracking_number(ExpressCarrierType.SF, "SF1569188465678") == ""

    def test_ems_mismatch(self):
        error = validate_tracking_number(ExpressCarrierType.EMS, "SF1569188465678")
        assert "EMS 单号格式错误" in error

    def test_sf_mismatch(self):
        error = validate_tracking_number(ExpressCarrierType.SF, "9841521162014")
        assert "顺丰单号格式错误" in error

    def test_unknown_carrier(self):
        error = validate_tracking_number(ExpressCarrierType.UNKNOWN, "9841521162014")
        assert "不支持的承运商" in error

    def test_empty_tracking_number(self):
        error = validate_tracking_number(ExpressCarrierType.EMS, "  ")
        assert error == "请输入快递单号。"
