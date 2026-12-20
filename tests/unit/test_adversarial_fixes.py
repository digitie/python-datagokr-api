from __future__ import annotations

import json
from datetime import datetime
from pathlib import Path
from typing import Any
from unittest.mock import AsyncMock

import httpx
import pytest
import respx

import datagokr
from datagokr import (
    ApiErrorResponse,
    ConfigError,
    DataGoKrClient,
    DataGoKrConfig,
    DataGoKrError,
    PublicMuseumArtGallery,
    PublicParkingLot,
    ResponseParseError,
    SchemaDriftError,
    TransportError,
    UnknownDatasetError,
    ValidationError,
    debug_error,
    get_api_catalog_entry,
    redact_sensitive,
    save_fixture,
)
from datagokr.services import FileDataService, pagination
from datagokr.services.file_data import _parse_response as parse_file_data_response
from datagokr.services.openapi import (
    TagoExpressBusService,
    TagoIntercityBusService,
)
from datagokr.services.openapi import (
    _body_items as openapi_body_items,
)
from datagokr.services.standard import _body_items as standard_body_items
from datagokr.transport import AsyncHttpxTransport


class _FakeTransport:
    def __init__(self, *responses: bytes) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, dict[str, Any] | None]] = []

    async def get(self, path: str, params: dict[str, Any] | None = None) -> bytes:
        self.calls.append((path, params))
        return self.responses.pop(0)

    async def aclose(self) -> None:
        return None


def test_public_exception_exports() -> None:
    for exc_cls in (
        DataGoKrError,
        ConfigError,
        ValidationError,
        UnknownDatasetError,
        TransportError,
        ResponseParseError,
        SchemaDriftError,
        ApiErrorResponse,
    ):
        assert hasattr(datagokr, exc_cls.__name__)
        assert exc_cls.__name__ in datagokr.__all__


def test_config_repr_hides_secrets() -> None:
    cfg = DataGoKrConfig(
        api_key="super-secret-api-key",
        rustfs_access_key_id="rustfs-access-secret",
        rustfs_secret_access_key="rustfs-secret-key",
    )
    rendered = repr(cfg)
    assert "super-secret-api-key" not in rendered
    assert "rustfs-access-secret" not in rendered
    assert "rustfs-secret-key" not in rendered


@pytest.mark.parametrize(
    "bad_base_url",
    [
        "http://api.data.go.kr/openapi",
        "https://evil.example.com/openapi",
    ],
)
def test_config_direct_init_validates_base_url(bad_base_url: str) -> None:
    with pytest.raises(ConfigError):
        DataGoKrConfig(api_key="k", base_url=bad_base_url)


@pytest.mark.parametrize("bad_timeout", [float("nan"), float("inf"), -1.0, 0.0, True])
def test_config_rejects_invalid_timeout(bad_timeout: Any) -> None:
    with pytest.raises(ConfigError):
        DataGoKrConfig.from_env(api_key="k", timeout=bad_timeout)
    with pytest.raises(ConfigError):
        DataGoKrConfig(api_key="k", timeout=bad_timeout)


@respx.mock
async def test_transport_catches_too_many_redirects_and_decoding_error_without_leaking_key() -> (
    None
):
    cfg = DataGoKrConfig(api_key="secret-redirect-key")
    transport = AsyncHttpxTransport(cfg)
    req = httpx.Request("GET", "https://api.data.go.kr/openapi/test?serviceKey=secret-redirect-key")

    respx.get("https://api.data.go.kr/openapi/test").mock(
        side_effect=httpx.TooManyRedirects("too many", request=req)
    )
    with pytest.raises(TransportError) as err1:
        await transport.get("test")
    assert "secret-redirect-key" not in str(err1.value)

    respx.get("https://api.data.go.kr/openapi/test").mock(
        side_effect=httpx.DecodingError("bad gzip", request=req)
    )
    with pytest.raises(TransportError) as err2:
        await transport.get("test")
    assert "secret-redirect-key" not in str(err2.value)

    await transport.aclose()


@respx.mock
async def test_transport_case_insensitive_service_key_redaction_and_retry_on_429_5xx(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("datagokr.transport.asyncio.sleep", AsyncMock())
    cfg = DataGoKrConfig(api_key=None)
    transport = AsyncHttpxTransport(cfg)

    respx.get("https://api.data.go.kr/openapi/test").mock(
        return_value=httpx.Response(403, content=b"forbidden")
    )
    with pytest.raises(TransportError) as err:
        await transport.get("test", params={"ServiceKey": "mixed-case-secret", "pageNo": 1})
    assert err.value.status_code == 403
    assert "mixed-case-secret" not in str(err.value)
    assert "ServiceKey" not in str(err.value)

    route = respx.get("https://api.data.go.kr/openapi/retry").mock(
        side_effect=[
            httpx.Response(429, content=b"rate limited"),
            httpx.Response(503, content=b"unavailable"),
            httpx.Response(200, content=b'{"ok": true}'),
        ]
    )
    body = await transport.get("retry")
    assert body == b'{"ok": true}'
    assert route.call_count == 3
    await transport.aclose()


async def test_client_aclose_closes_public_transport_even_if_primary_fails() -> None:
    client = DataGoKrClient(api_key="test-key")
    client._transport.aclose = AsyncMock(side_effect=RuntimeError("boom"))  # type: ignore[method-assign]
    public_close = AsyncMock()
    client._public_transport.aclose = public_close  # type: ignore[method-assign]

    with pytest.raises(RuntimeError, match="boom"):
        await client.aclose()

    public_close.assert_awaited_once()
    assert client.closed


def test_parse_response_handles_utf8_bom_cp949_and_malformed_payloads() -> None:
    bom_json = b'\xef\xbb\xbf{"response": {"header": {"resultCode": "00"}}}'
    assert pagination.parse_response(bom_json)["response"]["header"]["resultCode"] == "00"

    cp949_json = '{"name": "강릉"}'.encode("cp949")
    assert pagination.parse_response(cp949_json)["name"] == "강릉"
    assert parse_file_data_response(cp949_json)["name"] == "강릉"

    for bad_payload in (b"", b"   ", b"<html>maintenance</html>", b'{"truncated":', b"\xff\xfe"):
        with pytest.raises(ResponseParseError):
            pagination.parse_response(bad_payload)
        with pytest.raises(ResponseParseError):
            parse_file_data_response(bad_payload)


def test_body_items_does_not_emit_phantom_rows_for_empty_wrappers() -> None:
    for body in (
        {"items": {}},
        {"items": {"item": ""}},
        {"items": {"item": None}},
        {"items": []},
        {"items": [{}]},
    ):
        assert standard_body_items(body) == []
        assert openapi_body_items(body, item_keys=("item", "items", "row", "data")) == []

    # Single-object non-empty wrapper still works
    single = {"items": {"fcltyNm": "국립중앙박물관"}}
    assert standard_body_items(single) == [{"fcltyNm": "국립중앙박물관"}]
    assert openapi_body_items(single, item_keys=("item", "items", "row", "data")) == [
        {"fcltyNm": "국립중앙박물관"}
    ]


def test_whitespace_only_strings_coerce_to_none_and_parking_rejects_bool() -> None:
    museum = PublicMuseumArtGallery.model_validate(
        {
            "fcltyNm": "테스트박물관",
            "latitude": "   ",
            "longitude": "\t ",
            "adultChrge": " ",
            "referenceDate": "  ",
        }
    )
    assert museum.latitude is None
    assert museum.longitude is None
    assert museum.adult_chrge is None
    assert museum.reference_date is None

    parking = PublicParkingLot.model_validate(
        {
            "prkplceNm": "테스트주차장",
            "prkcmprt": True,
            "basicTime": "  ",
            "referenceDate": " ",
        }
    )
    assert parking.prkcmprt is None
    assert parking.basic_time is None
    assert parking.reference_date is None


def test_save_fixture_sanitizes_paths_and_redacts_all_sections(tmp_path: Path) -> None:
    for bad_name in ("../escape", "..", "a/b", r"a\b", ""):
        with pytest.raises(ValidationError):
            save_fixture(
                base_dir=tmp_path,
                function_name=bad_name,
                case_name="case1",
                description="test",
                input_data={},
                request_data={},
                response_data={},
                parsed_result={},
                processed_result=[],
            )

    saved = save_fixture(
        base_dir=tmp_path,
        function_name="kwater_sluice:hourly",
        case_name="case1",
        description="colon safe on windows",
        input_data={"serviceKey": "secret-1"},
        request_data={"url": "https://api.data.go.kr/x?serviceKey=secret-2"},
        response_data={"rustfs_secret_access_key": "secret-3"},
        parsed_result={"note": 'Authorization: Bearer secret-4 and "api_key": "secret-5"'},
        processed_result=[{"aws_secret_access_key": "secret-6"}],
    )
    assert saved.exists()
    assert saved.resolve().is_relative_to(tmp_path.resolve())
    text = saved.read_text(encoding="utf-8")
    for secret in ("secret-1", "secret-2", "secret-3", "secret-4", "secret-5", "secret-6"):
        assert secret not in text
    data = json.loads(text)
    assert data["function"] == "kwater_sluice:hourly"


def test_redact_sensitive_and_debug_error_classification() -> None:
    masked = redact_sensitive(
        {
            "rustfs_access_key_id": "rk1",
            "rustfs_secret_access_key": "rk2",
            "text": 'Authorization: Bearer tok123; "serviceKey": "sk999"',
        }
    )
    assert masked["rustfs_access_key_id"] == "<REDACTED>"
    assert masked["rustfs_secret_access_key"] == "<REDACTED>"
    assert "tok123" not in masked["text"]
    assert "sk999" not in masked["text"]

    parse_err = debug_error(ResponseParseError("bad json"))
    assert parse_err["failure_kind"] == "parse"
    assert parse_err["retryable"] is False

    drift_err = debug_error(SchemaDriftError("ep", {"name": ("name",)}))
    assert drift_err["failure_kind"] == "schema_drift"
    assert drift_err["retryable"] is False


def test_catalog_contracts_and_unknown_key() -> None:
    kwater = get_api_catalog_entry("kwater_sluice:hourly")
    assert kwater.supports_response_type is False

    file_entry = get_api_catalog_entry("file_data:datagokr_seoul_bookstores")
    assert file_entry.page_no_wire_param == "page"
    assert file_entry.num_rows_wire_param == "perPage"

    with pytest.raises(UnknownDatasetError):
        get_api_catalog_entry("does_not_exist")


async def test_iter_pages_rejects_non_positive_max_pages_and_handles_missing_total_count() -> None:
    transport = _FakeTransport(
        b'{"page": 1, "perPage": 1, "data": [{"name": "a"}]}',
        b'{"page": 2, "perPage": 1, "data": [{"name": "b"}]}',
        b'{"page": 3, "perPage": 1, "data": []}',
    )
    service = FileDataService(transport=transport)

    with pytest.raises(ValidationError, match="max_pages"):
        async for _ in service.iter_pages("datagokr_ansan_world_restaurants", max_pages=0):
            pass
    assert transport.calls == []

    pages = [
        page
        async for page in service.iter_pages("datagokr_ansan_world_restaurants", per_page=1)
    ]
    assert [len(p.items) for p in pages] == [1, 1, 0]

    async def _never_called(**_: Any) -> Any:
        raise AssertionError("should not be called")

    with pytest.raises(ValidationError, match="max_pages"):
        async for _ in pagination.iter_pages(
            _never_called, num_of_rows=10, max_pages=0, filters={}
        ):
            pass


async def test_tago_bus_rejects_datetime_and_blank_terminal_ids() -> None:
    transport = _FakeTransport()
    express = TagoExpressBusService(transport=transport)
    intercity = TagoIntercityBusService(transport=transport)

    for svc in (express, intercity):
        with pytest.raises(ValidationError, match="without a time"):
            await svc.timetable_list(
                departure_terminal_id="A",
                arrival_terminal_id="B",
                departure_date=datetime(2026, 9, 25, 10, 0),
            )
        with pytest.raises(ValidationError, match="required"):
            await svc.timetable_list(
                departure_terminal_id="   ",
                arrival_terminal_id="B",
                departure_date="20260925",
            )
    assert transport.calls == []


async def test_tago_bus_city_accepts_lowercase_and_camel_case_without_schema_drift() -> None:
    transport = _FakeTransport(
        b'{"response":{"header":{"resultCode":"00","resultMsg":"NORMAL SERVICE."},'
        b'"body":{"items":{"item":[{"citycode":"11","cityname":"Seoul"}]},"totalCount":1}}}',
        b'{"response":{"header":{"resultCode":"00","resultMsg":"NORMAL SERVICE."},'
        b'"body":{"items":{"item":[{"cityCode":"21","cityName":"Busan"}]},"totalCount":1}}}',
    )
    service = TagoExpressBusService(transport=transport, schema_drift="raise")

    lower_page = await service.city_list()
    camel_page = await service.city_list()
    assert lower_page.items[0].city_code == "11"
    assert lower_page.items[0].city_name == "Seoul"
    assert camel_page.items[0].city_code == "21"
    assert camel_page.items[0].city_name == "Busan"


def test_public_parking_institution_aliases() -> None:
    """같은 관리번호라도 제공기관이 다르면 소비자가 구별할 수 있어야 한다."""
    for code_key, name_key in (("insttCode", "insttNm"), ("instt_code", "instt_nm")):
        row = {"prkplceNo": "SAME", code_key: "CITY", name_key: "시청"}
        item = PublicParkingLot.model_validate({**row, "raw": row})
        assert (item.instt_code, item.instt_nm) == ("CITY", "시청")
        assert item.raw == row
