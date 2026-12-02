from __future__ import annotations

import json
from datetime import date, datetime
from typing import Any
from unittest.mock import patch

import pytest

from datagokr import DataGoKrClient
from datagokr.exceptions import ApiErrorResponse
from datagokr.services import TagoExpressBusService, TagoIntercityBusService
from datagokr.services.openapi import (
    EXPRESS_BUS_CITY_ENDPOINT,
    EXPRESS_BUS_CLASS_ENDPOINT,
    EXPRESS_BUS_TERMINAL_ENDPOINT,
    EXPRESS_BUS_TIMETABLE_ENDPOINT,
    INTERCITY_BUS_TERMINAL_ENDPOINT,
    INTERCITY_BUS_TIMETABLE_ENDPOINT,
)

# 이 파일의 표본 row는 일부 키만 싣는다 — 형식 변경 검사는 test_schema_drift.py가 본다.
pytestmark = pytest.mark.filterwarnings("ignore::datagokr.SchemaDriftWarning")


class FakeTransport:
    def __init__(self, *responses: bytes) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, dict[str, Any] | None]] = []

    async def get(self, path: str, params: dict[str, Any] | None = None) -> bytes:
        self.calls.append((path, params))
        return self.responses.pop(0)

    async def aclose(self) -> None:
        pass


def _response(items: list[dict[str, Any]], *, num_of_rows: int = 10) -> bytes:
    return json.dumps(
        {
            "response": {
                "header": {"resultCode": "00", "resultMsg": "NORMAL SERVICE"},
                "body": {
                    "pageNo": 1,
                    "numOfRows": num_of_rows,
                    "totalCount": len(items),
                    "items": {"item": items},
                },
            }
        }
    ).encode()


async def test_express_bus_reference_lists_are_typed_and_paginated() -> None:
    transport = FakeTransport(
        _response([{"terminalId": "NAEK010", "terminalNm": "서울경부"}]),
        _response([{"cityCode": "110", "cityName": "서울"}]),
        _response([{"gradeId": "1", "gradeNm": "프리미엄"}]),
    )
    service = TagoExpressBusService(schema_drift="warn", transport=transport)

    terminals = await service.terminal_list(terminal_name="서울", num_of_rows=10)
    cities = await service.city_list()
    classes = await service.class_list()

    assert terminals.total_count == 1
    assert terminals.items[0].terminal_id == "NAEK010"
    assert cities.items[0].city_code == "110"
    assert classes.items[0].grade_name == "프리미엄"
    assert transport.calls == [
        (
            EXPRESS_BUS_TERMINAL_ENDPOINT,
            {"pageNo": 1, "numOfRows": 10, "_type": "json", "terminalNm": "서울"},
        ),
        (EXPRESS_BUS_CITY_ENDPOINT, {"_type": "json"}),
        (EXPRESS_BUS_CLASS_ENDPOINT, {"_type": "json"}),
    ]


async def test_express_bus_timetable_serializes_typed_date_and_response() -> None:
    transport = FakeTransport(
        _response(
            [
                {
                    "routeId": "R001",
                    "depPlaceNm": "서울경부",
                    "arrPlaceNm": "부산",
                    "depPlandTime": 20260925060000,
                    "arrPlandTime": 20260925094000,
                    "gradeNm": "우등",
                    "charge": "38000",
                }
            ]
        )
    )
    service = TagoExpressBusService(schema_drift="warn", transport=transport)

    page = await service.timetable_list(
        departure_terminal_id="NAEK010",
        arrival_terminal_id="NAEK020",
        departure_date=date(2026, 9, 25),
        bus_grade_id="1",
    )

    assert page.items[0].adult_charge == 38000
    assert page.items[0].dep_place_name == "서울경부"
    assert page.items[0].dep_planned_time == "20260925060000"
    assert page.items[0].arr_planned_time == "20260925094000"
    assert transport.calls == [
        (
            EXPRESS_BUS_TIMETABLE_ENDPOINT,
            {
                "pageNo": 1,
                "numOfRows": 10,
                "_type": "json",
                "depTerminalId": "NAEK010",
                "arrTerminalId": "NAEK020",
                "depPlandTime": "20260925",
                "busGradeId": "1",
            },
        )
    ]


async def test_intercity_bus_uses_its_own_tago_endpoints() -> None:
    transport = FakeTransport(
        _response([{"terminalId": "123", "terminalNm": "강릉"}]),
        _response([], num_of_rows=20),
    )
    service = TagoIntercityBusService(schema_drift="warn", transport=transport)
    service_date = date(2026, 9, 25)

    with patch("datagokr.services.openapi.datetime") as mocked_datetime:
        mocked_datetime.now.return_value = datetime(2026, 9, 25, 12)
        terminals = await service.terminal_list()
        page = await service.timetable_list(
            departure_terminal_id="123",
            arrival_terminal_id="456",
            departure_date=service_date,
            num_of_rows=20,
        )

    assert terminals.items[0].terminal_name == "강릉"
    assert not page.items
    assert transport.calls[0][0] == INTERCITY_BUS_TERMINAL_ENDPOINT
    assert transport.calls[1] == (
        INTERCITY_BUS_TIMETABLE_ENDPOINT,
        {
            "pageNo": 1,
            "numOfRows": 20,
            "_type": "json",
            "depTerminalId": "123",
            "arrTerminalId": "456",
            "depPlandTime": service_date.strftime("%Y%m%d"),
        },
    )


async def test_tago_error_envelope_and_invalid_date_are_explicit() -> None:
    transport = FakeTransport(
        b'{"response":{"header":{"resultCode":"22","resultMsg":"LIMITED"}}}'
    )
    service = TagoExpressBusService(schema_drift="warn", transport=transport)

    with pytest.raises(ApiErrorResponse, match="22: LIMITED"):
        await service.city_list()
    with pytest.raises(ValueError, match="departure_date"):
        await service.timetable_list(
            departure_terminal_id="A",
            arrival_terminal_id="B",
            departure_date="2026-09-25",
        )


async def test_intercity_bus_rejects_non_today_before_provider_call() -> None:
    transport = FakeTransport()
    service = TagoIntercityBusService(schema_drift="warn", transport=transport)

    with pytest.raises(ValueError, match="only for today"):
        await service.timetable_list(
            departure_terminal_id="A",
            arrival_terminal_id="B",
            departure_date=date(2000, 1, 1),
        )
    assert transport.calls == []


async def test_tago_terminal_iterator_uses_paged_endpoint() -> None:
    transport = FakeTransport(
        _response([{"terminalId": "A", "terminalNm": "가"}], num_of_rows=1),
    )
    service = TagoExpressBusService(schema_drift="warn", transport=transport)

    terminals = [item async for item in service.iter_terminals(num_of_rows=1)]

    assert [item.terminal_id for item in terminals] == ["A"]
    assert len(transport.calls) == 1
    assert transport.calls[0] == (
        EXPRESS_BUS_TERMINAL_ENDPOINT,
        {"pageNo": 1, "numOfRows": 1, "_type": "json"},
    )


async def test_tago_endpoint_specific_filters_are_explicit() -> None:
    transport = FakeTransport(_response([{"terminalId": "A", "terminalNm": "가"}]))
    express = TagoExpressBusService(schema_drift="warn", transport=transport)

    with pytest.raises(ValueError, match="city_code"):
        await express.terminal_list(city_code="11")
    assert transport.calls == []

    with pytest.raises(ValueError, match="bus_grade_id"):
        service = TagoIntercityBusService(schema_drift="warn", transport=FakeTransport())
        await service.timetable_list(
            departure_terminal_id="A",
            arrival_terminal_id="B",
            departure_date=date(2026, 9, 25),
            bus_grade_id="1",
        )


async def test_tago_xml_gateway_error_and_invalid_calendar_date_are_explicit() -> None:
    transport = FakeTransport(
        b"<OpenAPI_ServiceResponse><cmmMsgHeader><returnReasonCode>22</returnReasonCode><returnAuthMsg>LIMITED</returnAuthMsg></cmmMsgHeader></OpenAPI_ServiceResponse>"
    )
    service = TagoIntercityBusService(schema_drift="warn", transport=transport)

    with pytest.raises(ApiErrorResponse, match="22: LIMITED"):
        await service.terminal_list()
    with pytest.raises(ValueError, match="valid calendar date"):
        await service.timetable_list(
            departure_terminal_id="A",
            arrival_terminal_id="B",
            departure_date="20260230",
        )


async def test_client_exposes_both_tago_bus_services() -> None:
    client = DataGoKrClient(schema_drift="warn", api_key="test-secret")

    assert isinstance(client.express_bus, TagoExpressBusService)
    assert isinstance(client.intercity_bus, TagoIntercityBusService)

    await client.aclose()
