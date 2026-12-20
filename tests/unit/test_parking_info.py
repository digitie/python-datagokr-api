from __future__ import annotations

from typing import Any

import httpx
import pytest

from datagokr import (
    ApiErrorResponse,
    DataGoKrClient,
    ResponseParseError,
    ValidationError,
    get_api_catalog_entry,
)

ID = "00000-19199-00003-00-1"
REALTIME = {
    "prk_center_id": ID,
    "pkfc_ParkingLots_total": "34",
    "pkfc_Available_ParkingLots_total": "0",
}
PAGE = {
    "resultCode": "0",
    "resultMsg": "SUCCESS",
    "pageNo": "1",
    "numOfRows": "10",
    "totalCount": "1",
    "PrkRealtimeInfo": [REALTIME],
}


@pytest.mark.parametrize(
    ("method", "key", "fields"),
    [
        (
            "facilities",
            "PrkSttusInfo",
            {
                "prk_plce_nm": "공영주차장",
                "prk_plce_entrc_la": "37.510818",
                "prk_cmprt_co": "103",
            },
        ),
        (
            "operations",
            "PrkOprInfo",
            {
                "opertn_bs_free_time": "0",
                "Sunday": {"opertn_start_time": "090000", "opertn_end_time": "180000"},
                "basic_info": {"parking_chrge_bs_chrge": "1200"},
                "fxamt_info": {"parking_chrge_one_day_chrge": "10000"},
            },
        ),
        ("realtime", "PrkRealtimeInfo", REALTIME),
    ],
)
async def test_parking_v1(method: str, key: str, fields: dict[str, Any]) -> None:
    row = {"prk_center_id": ID, **fields, "new_field": ""}

    def respond(request: httpx.Request) -> httpx.Response:
        endpoint = f"https://apis.data.go.kr/B553881/Parking_v1/{key}_v1"
        assert str(request.url.copy_with(query=None)) == endpoint
        entry = get_api_catalog_entry(f"parking_info:{method}")
        assert (entry.endpoint, entry.list_method) == (endpoint, method)
        assert dict(request.url.params) == {
            "format": "2",
            "pageNo": "2",
            "numOfRows": "10",
            "serviceKey": "test",
            "sidoCd": "11",
            "sigunguCd": "11110",
        }
        return httpx.Response(
            200,
            json={
                "resultCode": "0",
                "pageNo": "2",
                "numOfRows": "10",
                "totalCount": "11",
                key: [row],
            },
        )

    async with DataGoKrClient(
        api_key="test", http_transport=httpx.MockTransport(respond)
    ) as client:
        page = await getattr(client.parking_info, method)(
            page_no=2,
            num_of_rows=10,
            sido_cd="11",
            sigungu_cd="11110",
        )
    assert page.total_pages == 2
    (item,) = page.items
    assert item.prk_center_id == ID
    assert item.raw == row
    if method == "realtime":
        assert item.pkfc_available_parking_lots_total == 0
        assert item.pkfc_parking_lots_total == 34
    elif method == "facilities":
        assert item.prk_cmprt_co == 103
        assert item.prk_plce_entrc_la == 37.510818
    else:
        assert item.sunday["opertn_start_time"] == "090000"
        assert item.basic_info["parking_chrge_bs_chrge"] == "1200"


@pytest.mark.parametrize(
    "changes",
    [
        {"resultCode": ""},
        {"resultCode": None},
        {"pageNo": 2},
        {"totalCount": 0},
        {"totalCount": "x"},
        {"PrkRealtimeInfo": []},
        {"PrkRealtimeInfo": "bad"},
        {"PrkRealtimeInfo": [None]},
        {"PrkRealtimeInfo": [{"prk_center_id": ID}]},
        {"PrkRealtimeInfo": [{**REALTIME, "prk_center_id": ""}]},
        {"PrkRealtimeInfo": [{**REALTIME, "pkfc_Available_ParkingLots_total": False}]},
        {"PrkRealtimeInfo": [{**REALTIME, "pkfc_ParkingLots_total": "-1"}]},
    ],
)
async def test_malformed_page_is_not_empty_or_full(changes: dict[str, Any]) -> None:
    transport = httpx.MockTransport(lambda _: httpx.Response(200, json={**PAGE, **changes}))
    async with DataGoKrClient(http_transport=transport) as client:
        with pytest.raises(ResponseParseError):
            await client.parking_info.realtime()


async def test_empty_and_api_errors() -> None:
    responses = iter(
        [
            httpx.Response(200, json={**PAGE, "PrkRealtimeInfo": [], "totalCount": 0}),
            httpx.Response(200, json={"resultCode": "12", "resultMsg": "NO_OPENAPI_SERVICE_ERROR"}),
            httpx.Response(
                200,
                content=b"<OpenAPI_ServiceResponse><cmmMsgHeader>"
                b"<returnReasonCode>30</returnReasonCode>"
                b"</cmmMsgHeader></OpenAPI_ServiceResponse>",
            ),
        ]
    )
    async with DataGoKrClient(http_transport=httpx.MockTransport(lambda _: next(responses))) as c:
        assert not (await c.parking_info.realtime()).items
        for code in ("12", "30"):
            with pytest.raises(ApiErrorResponse) as exc:
                await c.parking_info.realtime()
            assert exc.value.code == code


@pytest.mark.parametrize(
    "params",
    [
        {"sido_cd": "1"},
        {"sigungu_cd": "abcde"},
        {"num_of_rows": 10000},
        {"page_no": False},
    ],
)
async def test_invalid_request(params: dict[str, Any]) -> None:
    async with DataGoKrClient(http_transport=httpx.MockTransport(lambda _: pytest.fail())) as c:
        with pytest.raises(ValidationError):
            await c.parking_info.facilities(**params)


async def test_xml_single_parking_record() -> None:
    xml = b"""<response>
      <resultCode>0</resultCode><pageNo>1</pageNo><numOfRows>10</numOfRows>
      <totalCount>1</totalCount><PrkRealtimeInfo><Prk>
        <prk_center_id>00000-19199-00003-00-1</prk_center_id>
        <pkfc_ParkingLots_total>34</pkfc_ParkingLots_total>
        <pkfc_Available_ParkingLots_total>0</pkfc_Available_ParkingLots_total>
      </Prk></PrkRealtimeInfo>
    </response>"""
    transport = httpx.MockTransport(lambda _: httpx.Response(200, content=xml))
    async with DataGoKrClient(http_transport=transport) as client:
        page = await client.parking_info.realtime(num_of_rows=10)
    assert page.items[0].raw == REALTIME


@pytest.mark.parametrize("gateway", [True, False])
@pytest.mark.parametrize("code", ["30", "key%2Bprivate", "123456", {"key": "private"}])
async def test_safe_error(gateway: bool, code: object) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        header = {"returnReasonCode": code, "errMsg": str(request.url)}
        payload = (
            {"OpenAPI_ServiceResponse": {"cmmMsgHeader": header}}
            if gateway
            else {"resultCode": code, "resultMsg": str(request.url) + " key+private"}
        )
        return httpx.Response(200, json=payload)

    async with DataGoKrClient(
        api_key="key+private", http_transport=httpx.MockTransport(respond)
    ) as client:
        with pytest.raises((ApiErrorResponse, ResponseParseError)) as caught:
            await client.parking_info.realtime()
        exc = caught.value
        assert "private" not in repr((str(exc), exc, exc.args, vars(exc)))
        if isinstance(exc, ApiErrorResponse):
            assert exc.code == ("30" if code == "30" else "UNKNOWN")
            assert exc.payload is None


@pytest.mark.parametrize(
    ("number", "length", "valid"),
    [(1, 1, False), (2, 9, False), (3, 1, False), (3, 2, True), (4, 0, True)],
)
async def test_fixed_offsets(number: int, length: int, valid: bool) -> None:
    data = {**PAGE, "pageNo": number, "totalCount": 22, "PrkRealtimeInfo": [REALTIME] * length}
    async with DataGoKrClient(
        http_transport=httpx.MockTransport(lambda _: httpx.Response(200, json=data))
    ) as client:
        result = client.parking_info.realtime(page_no=number, num_of_rows=10)
        if valid:
            assert len((await result).items) == length
        else:
            with pytest.raises(ResponseParseError):
                await result
