from __future__ import annotations

import re
from collections.abc import AsyncIterator, Iterable, Mapping
from datetime import date, datetime
from typing import Any, Generic, TypeVar
from zoneinfo import ZoneInfo

from pydantic import TypeAdapter

from datagokr._schema_drift import (
    FieldTable,
    SchemaDriftMode,
    check_schema_drift,
    expected_fields,
    validate_mode,
)
from datagokr.config import DEFAULT_MAX_PAGE_SIZE
from datagokr.exceptions import ApiErrorResponse, ResponseParseError, ValidationError
from datagokr.models import (
    AgriWeatherObservationStation,
    KwaterSluiceRecord,
    OpenApiPage,
    StandardItem,
    TagoBusCity,
    TagoBusClass,
    TagoBusTerminal,
    TagoBusTimetable,
    TagoTrainCity,
    TagoTrainClass,
    TagoTrainStation,
    TagoTrainTimetable,
)
from datagokr.services import pagination
from datagokr.transport import AsyncTransport

_DATETIME_TYPE = datetime

AGRI_WEATHER_STATION_ENDPOINT = "https://apis.data.go.kr/1390802/AgriWeather/getObsrSpotList"
KWATER_SLUICE_HOUR_ENDPOINT = (
    "https://apis.data.go.kr/B500001/dam/sluicePresentCondition/hourlist"
)
KWATER_SLUICE_TEN_MINUTE_ENDPOINT = (
    "https://apis.data.go.kr/B500001/dam/sluicePresentCondition/list"
)
KWATER_SLUICE_DAY_ENDPOINT = (
    "https://apis.data.go.kr/B500001/dam/sluicePresentCondition/daylist"
)
EXPRESS_BUS_TERMINAL_ENDPOINT = "https://apis.data.go.kr/1613000/ExpBusInfo/GetExpBusTrminlList"
EXPRESS_BUS_CITY_ENDPOINT = "https://apis.data.go.kr/1613000/ExpBusInfo/GetCtyCodeList"
EXPRESS_BUS_CLASS_ENDPOINT = "https://apis.data.go.kr/1613000/ExpBusInfo/GetExpBusGradList"
EXPRESS_BUS_TIMETABLE_ENDPOINT = "https://apis.data.go.kr/1613000/ExpBusInfo/GetStrtpntAlocFndExpbusInfo"
INTERCITY_BUS_TERMINAL_ENDPOINT = "https://apis.data.go.kr/1613000/SuburbsBusInfo/GetSuberbsBusTrminlList"
INTERCITY_BUS_CITY_ENDPOINT = "https://apis.data.go.kr/1613000/SuburbsBusInfo/GetCtyCodeList"
INTERCITY_BUS_CLASS_ENDPOINT = "https://apis.data.go.kr/1613000/SuburbsBusInfo/GetSuberbsBusGradList"
INTERCITY_BUS_TIMETABLE_ENDPOINT = "https://apis.data.go.kr/1613000/SuburbsBusInfo/GetStrtpntAlocFndSuberbsBusInfo"
TRAIN_STATION_ENDPOINT = "https://apis.data.go.kr/1613000/TrainInfo/GetCtyAcctoTrainSttnList"
TRAIN_CITY_ENDPOINT = "https://apis.data.go.kr/1613000/TrainInfo/GetCtyCodeList"
TRAIN_CLASS_ENDPOINT = "https://apis.data.go.kr/1613000/TrainInfo/GetVhcleKndList"
TRAIN_TIMETABLE_ENDPOINT = "https://apis.data.go.kr/1613000/TrainInfo/GetStrtpntAlocFndTrainInfo"

T = TypeVar("T", bound=StandardItem)


class DataGoKrOpenApiService(Generic[T]):
    """Generic service for non-standard data.go.kr OpenAPI list responses."""

    def __init__(
        self,
        *,
        transport: AsyncTransport,
        endpoint: str,
        model_type: type[T],
        page_no_param: str = "pageNo",
        num_rows_param: str = "numOfRows",
        response_type_param: str | None = "_type",
        response_type_value: str | None = "json",
        body_item_keys: tuple[str, ...] = ("item", "items", "row", "data"),
        default_num_of_rows: int = 10,
        strict_tago_response: bool = False,
        schema_drift: SchemaDriftMode = "raise",
        optional_fields: Iterable[str] = (),
        schema_verified: bool = True,
    ) -> None:
        self._transport = transport
        self.endpoint = endpoint
        self._adapter: TypeAdapter[T] = TypeAdapter(model_type)
        self._schema_drift = validate_mode(schema_drift)
        self._fields = expected_fields(
            model_type, optional=optional_fields, verified=schema_verified
        )
        self._page_no_param = page_no_param
        self._num_rows_param = num_rows_param
        self._response_type_param = response_type_param
        self._response_type_value = response_type_value
        self._body_item_keys = body_item_keys
        self._default_num_of_rows = default_num_of_rows
        self._strict_tago_response = strict_tago_response

    @property
    def page_no_param(self) -> str:
        """실제 요청 URL에 실리는 페이지 번호 쿼리 파라미터명입니다."""
        return self._page_no_param

    @property
    def num_rows_param(self) -> str:
        """실제 요청 URL에 실리는 페이지당 행 수 쿼리 파라미터명입니다."""
        return self._num_rows_param

    async def list(
        self,
        *,
        page_no: int = 1,
        num_of_rows: int | None = None,
        **filters: Any,
    ) -> OpenApiPage[T]:
        if page_no <= 0:
            raise ValidationError("page_no must be greater than 0")
        resolved_num_of_rows = (
            self._default_num_of_rows if num_of_rows is None else num_of_rows
        )
        if resolved_num_of_rows <= 0 or resolved_num_of_rows > DEFAULT_MAX_PAGE_SIZE:
            raise ValidationError(f"num_of_rows must be between 1 and {DEFAULT_MAX_PAGE_SIZE}")

        params: dict[str, Any] = {
            self._page_no_param: page_no,
            self._num_rows_param: resolved_num_of_rows,
        }
        if self._response_type_param and self._response_type_value:
            params[self._response_type_param] = self._response_type_value
        for key, value in filters.items():
            if value not in (None, ""):
                params[key] = value

        payload = pagination.parse_response(await self._transport.get(self.endpoint, params=params))
        body = _tago_body(payload) if self._strict_tago_response else _response_body(payload)
        header = _response_header(payload)
        _raise_for_error(header, payload)
        raw_items = (
            _tago_items(body) if self._strict_tago_response
            else _body_items(body, item_keys=self._body_item_keys)
        )
        if self._strict_tago_response and "totalCount" not in body:
            raise ResponseParseError("TAGO paged response requires totalCount")
        if self._strict_tago_response:
            for field, expected in (("pageNo", page_no), ("numOfRows", resolved_num_of_rows)):
                value = body.get(field, expected)
                if (
                    isinstance(value, bool) or not isinstance(value, (int, str))
                    or not re.fullmatch(r"[0-9]{1,18}", str(value))
                    or int(value) != expected
                ):
                    raise ResponseParseError("TAGO pagination does not match the requested page")
            remaining = max(0, int(body["totalCount"]) - (page_no - 1) * resolved_num_of_rows)
            if len(raw_items) != min(resolved_num_of_rows, remaining):
                raise ResponseParseError("TAGO page contradicts its remaining totalCount")
        declared_total = pagination.optional_int_value(
            pagination.first(body, "totalCount", "Total_Count", "total_count"),
        )
        if (
            not raw_items
            and declared_total
            and declared_total > (page_no - 1) * resolved_num_of_rows
        ):
            # 선언 건수로는 이 페이지에 행이 있어야 한다 — items 구조가 바뀌었거나 비었다.
            raise ResponseParseError(
                f"{self.endpoint}: totalCount {declared_total} but page {page_no} has no items"
            )
        check_schema_drift(
            raw_items, endpoint=self.endpoint, fields=self._fields, mode=self._schema_drift
        )
        items = [self._adapter.validate_python({**raw, "raw": dict(raw)}) for raw in raw_items]
        return OpenApiPage[T](
            total_count=declared_total,
            page_no=pagination.int_value(
                pagination.first(body, "pageNo", "Page_No", "page_no"), page_no
            ),
            num_of_rows=pagination.int_value(
                pagination.first(body, "numOfRows", "Rcdcnt", "num_of_rows"),
                resolved_num_of_rows,
            ),
            items=items,
        )

    def iter_pages(
        self,
        *,
        num_of_rows: int | None = None,
        max_pages: int | None = None,
        **filters: Any,
    ) -> AsyncIterator[OpenApiPage[T]]:
        return pagination.iter_pages(
            self.list, num_of_rows=num_of_rows, max_pages=max_pages, filters=filters
        )

    def iter_all(
        self,
        *,
        num_of_rows: int | None = None,
        max_pages: int | None = None,
        **filters: Any,
    ) -> AsyncIterator[T]:
        return pagination.iter_all(
            self.iter_pages, num_of_rows=num_of_rows, max_pages=max_pages, filters=filters
        )


class AgriWeatherService:
    """농촌진흥청 국립농업과학원 농업기상 OpenAPI facade."""

    def __init__(
        self, *, transport: AsyncTransport, schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        self.observation_stations = DataGoKrOpenApiService[AgriWeatherObservationStation](
            transport=transport,
            endpoint=AGRI_WEATHER_STATION_ENDPOINT,
            model_type=AgriWeatherObservationStation,
            page_no_param="Page_No",
            num_rows_param="Page_Size",
            response_type_param=None,
            response_type_value=None,
            body_item_keys=("item", "items", "row"),
            default_num_of_rows=10,
            schema_drift=schema_drift,
            # 운영 키 403 — 실제 응답 미확인(2026-12-02). 경고만 낸다.
            schema_verified=False,
        )

    async def station_list(
        self,
        *,
        page_no: int = 1,
        num_of_rows: int = 10,
        obsr_spot_nm: str | None = None,
        obsr_spot_code: str | None = None,
        do_se_code: str | None = None,
        mgc_code: str | None = None,
        obsr_begin_datetm: str | None = None,
    ) -> OpenApiPage[AgriWeatherObservationStation]:
        return await self.observation_stations.list(
            page_no=page_no,
            num_of_rows=num_of_rows,
            Obsr_Spot_Nm=obsr_spot_nm,
            Obsr_Spot_Code=obsr_spot_code,
            Do_Se_Code=do_se_code,
            Mgc_Code=mgc_code,
            Obsr_Begin_Datetm=obsr_begin_datetm,
        )


# 응답 행이 댐 코드를 싣지 않을 수 있어 요청 값으로 채운다(``_with_damcode``) — 검사에서 뺀다.
# 수문 표는 운영 키 403이라 실제 응답 미확인(2026-12-02) — ``schema_verified=False``로 경고만 낸다.
_KWATER_OPTIONAL = frozenset({"damcode"})
# 고속버스 터미널 목록은 도시명을 싣지 않는다(2026-12-02 실측: terminalId·terminalNm뿐). 시외버스는
# 싣는다 — 같은 모델을 쓰므로 고속버스 쪽에서만 뺀다.
_EXPRESS_TERMINAL_OPTIONAL = frozenset({"city_name"})


class KwaterSluiceService:
    """한국수자원공사 수문 운영 정보 OpenAPI facade."""

    def __init__(
        self, *, transport: AsyncTransport, schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        self.hourly = DataGoKrOpenApiService[KwaterSluiceRecord](
            transport=transport,
            endpoint=KWATER_SLUICE_HOUR_ENDPOINT,
            model_type=KwaterSluiceRecord,
            schema_drift=schema_drift,
            optional_fields=_KWATER_OPTIONAL,
            schema_verified=False,
        )
        self.ten_minutes = DataGoKrOpenApiService[KwaterSluiceRecord](
            transport=transport,
            endpoint=KWATER_SLUICE_TEN_MINUTE_ENDPOINT,
            model_type=KwaterSluiceRecord,
            schema_drift=schema_drift,
            optional_fields=_KWATER_OPTIONAL,
            schema_verified=False,
        )
        self.daily = DataGoKrOpenApiService[KwaterSluiceRecord](
            transport=transport,
            endpoint=KWATER_SLUICE_DAY_ENDPOINT,
            model_type=KwaterSluiceRecord,
            schema_drift=schema_drift,
            optional_fields=_KWATER_OPTIONAL,
            schema_verified=False,
        )

    async def hour_list(
        self,
        *,
        damcode: str,
        stdt: str,
        eddt: str,
        page_no: int = 1,
        num_of_rows: int = 10,
    ) -> OpenApiPage[KwaterSluiceRecord]:
        page = await self.hourly.list(
            page_no=page_no,
            num_of_rows=num_of_rows,
            damcode=damcode,
            stdt=stdt,
            eddt=eddt,
        )
        return _with_damcode(page, damcode)

    async def ten_minute_list(
        self,
        *,
        damcode: str,
        stdt: str,
        eddt: str,
        page_no: int = 1,
        num_of_rows: int = 10,
    ) -> OpenApiPage[KwaterSluiceRecord]:
        page = await self.ten_minutes.list(
            page_no=page_no,
            num_of_rows=num_of_rows,
            damcode=damcode,
            stdt=stdt,
            eddt=eddt,
        )
        return _with_damcode(page, damcode)

    async def day_list(
        self,
        *,
        damcode: str,
        stdt: str,
        eddt: str,
        page_no: int = 1,
        num_of_rows: int = 10,
    ) -> OpenApiPage[KwaterSluiceRecord]:
        page = await self.daily.list(
            page_no=page_no,
            num_of_rows=num_of_rows,
            damcode=damcode,
            stdt=stdt,
            eddt=eddt,
        )
        return _with_damcode(page, damcode)


def _response_body(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    response = payload.get("response", payload)
    if isinstance(response, Mapping):
        body = response.get("body") or response.get("Body") or response
        if isinstance(body, Mapping):
            return body
    return {}


def _response_header(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    response = payload.get("response", payload)
    if isinstance(response, Mapping):
        header = response.get("header") or response.get("Header")
        if isinstance(header, Mapping):
            return header
    # data.go.kr gateway errors can be returned as an HTTP 200 XML
    # ``OpenAPI_ServiceResponse`` envelope rather than the endpoint's normal
    # ``response.header`` shape.  Treating one as an empty page would conceal
    # authentication and quota failures from every TAGO caller.
    gateway = payload.get("OpenAPI_ServiceResponse")
    if isinstance(gateway, Mapping):
        header = gateway.get("cmmMsgHeader")
        if isinstance(header, Mapping):
            return header
    return {}


def _body_items(body: Mapping[str, Any], *, item_keys: tuple[str, ...]) -> list[Mapping[str, Any]]:
    items = pagination.first(body, *item_keys)
    if isinstance(items, Mapping):
        if not items:
            return []
        if any(key in items for key in item_keys):
            nested = pagination.first(items, *item_keys)
            if nested is None:
                return []
            items = nested
        else:
            return [items]
    if isinstance(items, Mapping):
        return [items] if items else []
    if isinstance(items, list | tuple):
        return [item for item in items if isinstance(item, Mapping) and item]
    return []


def _raise_for_error(header: Mapping[str, Any], payload: Mapping[str, Any]) -> None:
    code = pagination.optional_str(
        pagination.first(header, "resultCode", "Result_Code", "result_code", "returnReasonCode")
    )
    message = (
        pagination.optional_str(
            pagination.first(header, "resultMsg", "Result_Msg", "result_msg", "returnAuthMsg")
        )
        or ""
    )
    if code in (None, "", "00", "200", "NORMAL_CODE"):
        return
    if code == "03":
        return
    raise ApiErrorResponse(code=str(code), message=message, payload=dict(payload))


def _tago_body(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    header = _response_header(payload)
    code = pagination.optional_str(pagination.first(header, "resultCode", "returnReasonCode"))
    if not code:
        raise ResponseParseError("TAGO response requires an explicit result code")
    _raise_for_error(header, payload)
    response = payload.get("response")
    body = response.get("body") if isinstance(response, Mapping) else None
    if code == "03":
        if not isinstance(body, Mapping) and body not in (None, "", []):
            raise ResponseParseError("TAGO no-data response has an invalid body")
        if isinstance(body, Mapping):
            no_data = {"items": "", **body}
            if _tago_items(no_data) or int(no_data.get("totalCount", 0)) != 0:
                raise ResponseParseError("TAGO no-data response contradicts its body")
        return {"items": "", "totalCount": 0}
    if not isinstance(body, Mapping):
        raise ResponseParseError("TAGO success response requires a body")
    return body


def _tago_items(body: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    if "items" not in body:
        raise ResponseParseError("TAGO success body requires items")
    raw = body["items"]
    if isinstance(raw, Mapping) and raw:
        if "item" not in raw:
            raise ResponseParseError("TAGO items wrapper requires item")
        raw = raw["item"]
    if raw is None or raw == "" or raw == {}:
        rows: list[Mapping[str, Any]] = []
    elif isinstance(raw, Mapping):
        rows = [raw]
    elif isinstance(raw, list) and all(isinstance(row, Mapping) and row for row in raw):
        rows = raw
    else:
        raise ResponseParseError("TAGO items must contain only non-empty objects")
    if "totalCount" in body:
        count = body["totalCount"]
        if (
            isinstance(count, bool) or not isinstance(count, (int, str))
            or not re.fullmatch(r"[0-9]{1,18}", str(count))
        ):
            raise ResponseParseError("TAGO totalCount must be a non-negative integer")
        if int(count) < len(rows):
            raise ResponseParseError("TAGO totalCount contradicts its items")
    return rows


def _with_damcode(
    page: OpenApiPage[KwaterSluiceRecord],
    damcode: str,
) -> OpenApiPage[KwaterSluiceRecord]:
    for item in page.items:
        if item.damcode is None:
            item.damcode = damcode
    return page


class _TagoBusService:
    """TAGO 버스 서비스가 공통으로 쓰는 typed OpenAPI facade."""

    def __init__(
        self,
        *,
        transport: AsyncTransport,
        terminal_endpoint: str,
        city_endpoint: str,
        class_endpoint: str,
        timetable_endpoint: str,
        supports_terminal_city_code: bool,
        supports_bus_grade: bool,
        schema_drift: SchemaDriftMode = "raise",
        terminal_optional_fields: Iterable[str] = (),
    ) -> None:
        self.terminals = DataGoKrOpenApiService[TagoBusTerminal](
            transport=transport,
            endpoint=terminal_endpoint,
            model_type=TagoBusTerminal,
            strict_tago_response=True,
            schema_drift=schema_drift,
            optional_fields=terminal_optional_fields,
        )
        self._schema_drift = validate_mode(schema_drift)
        self._transport = transport
        self._city_endpoint = city_endpoint
        self._class_endpoint = class_endpoint
        self._supports_terminal_city_code = supports_terminal_city_code
        self._supports_bus_grade = supports_bus_grade
        self._city_adapter: TypeAdapter[TagoBusCity] = TypeAdapter(TagoBusCity)
        self._class_adapter: TypeAdapter[TagoBusClass] = TypeAdapter(TagoBusClass)
        self._city_fields = expected_fields(TagoBusCity)
        self._class_fields = expected_fields(TagoBusClass)
        self.timetables = DataGoKrOpenApiService[TagoBusTimetable](
            transport=transport,
            endpoint=timetable_endpoint,
            model_type=TagoBusTimetable,
            strict_tago_response=True,
            schema_drift=schema_drift,
        )

    async def terminal_list(
        self,
        *,
        terminal_name: str | None = None,
        city_code: str | None = None,
        page_no: int = 1,
        num_of_rows: int = 10,
    ) -> OpenApiPage[TagoBusTerminal]:
        if city_code is not None and not self._supports_terminal_city_code:
            raise ValidationError("city_code is supported only by intercity bus terminals")
        return await self.terminals.list(
            page_no=page_no,
            num_of_rows=num_of_rows,
            terminalNm=terminal_name,
            cityCode=city_code if self._supports_terminal_city_code else None,
        )

    def iter_terminals(
        self,
        *,
        terminal_name: str | None = None,
        city_code: str | None = None,
        num_of_rows: int | None = None,
        max_pages: int | None = None,
    ) -> AsyncIterator[TagoBusTerminal]:
        if city_code is not None and not self._supports_terminal_city_code:
            raise ValidationError("city_code is supported only by intercity bus terminals")
        return self.terminals.iter_all(
            terminalNm=terminal_name,
            cityCode=city_code if self._supports_terminal_city_code else None,
            num_of_rows=num_of_rows,
            max_pages=max_pages,
        )

    async def city_list(self) -> OpenApiPage[TagoBusCity]:
        return await self._unpaged_reference_list(
            self._city_endpoint, self._city_adapter, self._city_fields
        )

    async def class_list(self) -> OpenApiPage[TagoBusClass]:
        return await self._unpaged_reference_list(
            self._class_endpoint, self._class_adapter, self._class_fields
        )

    async def timetable_list(
        self,
        *,
        departure_terminal_id: str,
        arrival_terminal_id: str,
        departure_date: date | str,
        bus_grade_id: str | None = None,
        page_no: int = 1,
        num_of_rows: int = 10,
    ) -> OpenApiPage[TagoBusTimetable]:
        if not departure_terminal_id.strip() or not arrival_terminal_id.strip():
            raise ValidationError("departure_terminal_id and arrival_terminal_id are required")
        if bus_grade_id is not None and not self._supports_bus_grade:
            raise ValidationError("bus_grade_id is supported only by express bus timetables")
        service_date, serialized_date = _tago_date(departure_date)
        self._validate_service_date(service_date)
        return await self.timetables.list(
            page_no=page_no,
            num_of_rows=num_of_rows,
            depTerminalId=departure_terminal_id,
            arrTerminalId=arrival_terminal_id,
            depPlandTime=serialized_date,
            busGradeId=bus_grade_id if self._supports_bus_grade else None,
        )

    async def _unpaged_reference_list(
        self, endpoint: str, adapter: TypeAdapter[T], fields: FieldTable
    ) -> OpenApiPage[T]:
        return await _tago_reference_list(
            self._transport, endpoint, adapter, fields=fields, schema_drift=self._schema_drift
        )

    def _validate_service_date(self, service_date: date) -> None:
        return None


class TagoExpressBusService(_TagoBusService):
    """국토교통부 TAGO 고속버스정보(15098522) facade."""

    def __init__(
        self, *, transport: AsyncTransport, schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        super().__init__(
            transport=transport,
            terminal_endpoint=EXPRESS_BUS_TERMINAL_ENDPOINT,
            city_endpoint=EXPRESS_BUS_CITY_ENDPOINT,
            class_endpoint=EXPRESS_BUS_CLASS_ENDPOINT,
            timetable_endpoint=EXPRESS_BUS_TIMETABLE_ENDPOINT,
            supports_terminal_city_code=False,
            supports_bus_grade=True,
            schema_drift=schema_drift,
            terminal_optional_fields=_EXPRESS_TERMINAL_OPTIONAL,
        )


class TagoIntercityBusService(_TagoBusService):
    """국토교통부 TAGO 시외버스정보(15098541) facade."""

    def __init__(
        self, *, transport: AsyncTransport, schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        super().__init__(
            transport=transport,
            terminal_endpoint=INTERCITY_BUS_TERMINAL_ENDPOINT,
            city_endpoint=INTERCITY_BUS_CITY_ENDPOINT,
            class_endpoint=INTERCITY_BUS_CLASS_ENDPOINT,
            timetable_endpoint=INTERCITY_BUS_TIMETABLE_ENDPOINT,
            supports_terminal_city_code=True,
            supports_bus_grade=False,
            schema_drift=schema_drift,
        )

    def _validate_service_date(self, service_date: date) -> None:
        today = datetime.now(ZoneInfo("Asia/Seoul")).date()
        if service_date != today:
            raise ValidationError(
                "intercity bus timetables are available only for today in Asia/Seoul"
            )


def _tago_date(value: date | str) -> tuple[date, str]:
    if isinstance(value, _DATETIME_TYPE):
        raise ValidationError("departure_date must be a date without a time")
    if isinstance(value, date):
        return value, f"{value.year:04d}{value.month:02d}{value.day:02d}"
    if re.fullmatch(r"[0-9]{8}", value):
        try:
            parsed = date.fromisoformat(f"{value[:4]}-{value[4:6]}-{value[6:]}")
        except ValueError as exc:
            raise ValidationError("departure_date must be a valid calendar date") from exc
        return parsed, value
    raise ValidationError("departure_date must be a date or YYYYMMDD string")


async def _tago_reference_list(
    transport: AsyncTransport,
    endpoint: str,
    adapter: TypeAdapter[T],
    *,
    fields: FieldTable,
    schema_drift: SchemaDriftMode,
) -> OpenApiPage[T]:
    payload = pagination.parse_response(await transport.get(endpoint, params={"_type": "json"}))
    body = _tago_body(payload)
    raw_items = _tago_items(body)
    if "totalCount" in body and int(body["totalCount"]) != len(raw_items):
        raise ResponseParseError("TAGO unpaged response totalCount contradicts its items")
    check_schema_drift(raw_items, endpoint=endpoint, fields=fields, mode=schema_drift)
    items = [adapter.validate_python({**raw, "raw": dict(raw)}) for raw in raw_items]
    return OpenApiPage[T](total_count=len(items), page_no=1, num_of_rows=len(items), items=items)


class TagoTrainService:
    """국토교통부 TAGO 열차정보(15098552). 별도 활용신청 권한이 필요하다."""

    def __init__(
        self, *, transport: AsyncTransport, schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        self._transport = transport
        self._schema_drift = validate_mode(schema_drift)
        self.stations = DataGoKrOpenApiService[TagoTrainStation](
            transport=transport, endpoint=TRAIN_STATION_ENDPOINT, model_type=TagoTrainStation,
            strict_tago_response=True, schema_drift=schema_drift,
        )
        self.timetables = DataGoKrOpenApiService[TagoTrainTimetable](
            transport=transport, endpoint=TRAIN_TIMETABLE_ENDPOINT, model_type=TagoTrainTimetable,
            strict_tago_response=True, schema_drift=schema_drift,
        )

    async def city_list(self) -> OpenApiPage[TagoTrainCity]:
        return await _tago_reference_list(
            self._transport, TRAIN_CITY_ENDPOINT, TypeAdapter(TagoTrainCity),
            fields=expected_fields(TagoTrainCity), schema_drift=self._schema_drift,
        )

    async def class_list(self) -> OpenApiPage[TagoTrainClass]:
        return await _tago_reference_list(
            self._transport, TRAIN_CLASS_ENDPOINT, TypeAdapter(TagoTrainClass),
            fields=expected_fields(TagoTrainClass), schema_drift=self._schema_drift,
        )

    async def station_list(
        self, *, city_code: str, page_no: int = 1, num_of_rows: int = 10,
    ) -> OpenApiPage[TagoTrainStation]:
        if not city_code.strip():
            raise ValidationError("city_code is required")
        return await self.stations.list(
            cityCode=city_code, page_no=page_no, num_of_rows=num_of_rows,
        )

    def iter_stations(
        self, *, city_code: str, num_of_rows: int | None = None, max_pages: int | None = None,
    ) -> AsyncIterator[TagoTrainStation]:
        if not city_code.strip():
            raise ValidationError("city_code is required")
        return self.stations.iter_all(
            cityCode=city_code, num_of_rows=num_of_rows, max_pages=max_pages,
        )

    async def timetable_list(
        self, *, departure_station_id: str, arrival_station_id: str,
        departure_date: date | str, train_grade_code: str | None = None,
        page_no: int = 1, num_of_rows: int = 10,
    ) -> OpenApiPage[TagoTrainTimetable]:
        if not departure_station_id.strip() or not arrival_station_id.strip():
            raise ValidationError("departure_station_id and arrival_station_id are required")
        if isinstance(departure_date, _DATETIME_TYPE):
            raise ValidationError("departure_date must be a date without a time")
        _, serialized_date = _tago_date(departure_date)
        return await self.timetables.list(
            depPlaceId=departure_station_id, arrPlaceId=arrival_station_id,
            depPlandTime=serialized_date, trainGradeCode=train_grade_code,
            page_no=page_no, num_of_rows=num_of_rows,
        )
