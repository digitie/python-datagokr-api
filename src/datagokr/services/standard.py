from __future__ import annotations

from collections.abc import AsyncIterator, Iterable, Mapping
from typing import Any, Generic, TypeVar

from pydantic import TypeAdapter, ValidationError

from datagokr._schema_drift import (
    MIN_ROWS_FOR_VALUE_KEYS,
    SchemaDriftMode,
    check_schema_drift,
    expected_fields,
    validate_mode,
)
from datagokr.config import DEFAULT_MAX_PAGE_SIZE
from datagokr.exceptions import ApiErrorResponse, ResponseParseError
from datagokr.exceptions import ValidationError as DataGoKrValidationError
from datagokr.models import (
    PublicCityPark,
    PublicCulturalFestival,
    PublicMuseumArtGallery,
    PublicParkingLot,
    PublicRecreationForest,
    PublicRuralExperienceVillage,
    PublicSpecialStreet,
    PublicTouristAttraction,
    PublicTraditionalMarket,
    StandardItem,
    StandardPage,
)
from datagokr.services import pagination
from datagokr.services.standard_file import (
    CITY_PARK_FILE,
    MUSEUM_ART_GALLERY_FILE,
    PARKING_LOT_FILE,
    RECREATION_FOREST_FILE,
    RURAL_EXPERIENCE_VILLAGE_FILE,
    SPECIAL_STREET_FILE,
    TOURIST_ATTRACTION_FILE,
    TRADITIONAL_MARKET_FILE,
    StandardFileSource,
    StandardFileSpec,
)
from datagokr.transport import AsyncTransport

MUSEUM_ART_GALLERY_ENDPOINT = "tn_pubr_public_museum_artgr_info_api"
PARKING_LOT_ENDPOINT = "tn_pubr_prkplce_info_api"
TOURIST_ATTRACTION_ENDPOINT = "tn_pubr_public_trrsrt_api"
CULTURAL_FESTIVAL_ENDPOINT = "tn_pubr_public_cltur_fstvl_api"
SPECIAL_STREET_ENDPOINT = "tn_pubr_public_area_spcliz_stret_api"
TRADITIONAL_MARKET_ENDPOINT = "tn_pubr_public_trdit_mrkt_api"
CITY_PARK_ENDPOINT = "tn_pubr_public_cty_park_info_api"
RURAL_EXPERIENCE_VILLAGE_ENDPOINT = "tn_pubr_public_frhl_exprn_vilage_api"
RECREATION_FOREST_ENDPOINT = "tn_pubr_public_rcrfrst_api"

DEFAULT_MAX_PAGES = 10_000

# 전통시장·특화거리 Open API에서 통째로 없을 수 있는 필드 — 형식 변경 검사에서 뺀다.
# - ``instt_nm``: 출력결과 명세(공공데이터포털 상세 화면, 2026-12-02 확인)에 없다. 공개 파일에만
#   있는 제공기관명이다.
# - ``instt_code``: 명세에는 있지만 공식 상세 화면에서 옮긴 기록 표본
#   (``tests/unit/fixtures/traditional_market_page.json``)에는 없다.
_MARKET_OPEN_API_OPTIONAL = frozenset({"instt_nm", "instt_code"})

T = TypeVar("T", bound=StandardItem)


class StandardOpenApiService(Generic[T]):
    """Generic data.go.kr standard dataset service."""

    def __init__(
        self,
        *,
        transport: AsyncTransport,
        endpoint: str,
        model_type: type[T],
        schema_drift: SchemaDriftMode = "raise",
        optional_fields: Iterable[str] = (),
        schema_verified: bool = False,
    ) -> None:
        # 표준데이터 Open API 9종은 운영 키가 403이라 실제 응답으로 확인하지 못했다(2026-12-02) —
        # 표는 미검증이고 키가 사라져도 경고만 낸다. 승격 절차는 ``datagokr._schema_drift``.
        self._transport = transport
        self.endpoint = endpoint
        self._model_type = model_type
        self._adapter: TypeAdapter[T] = TypeAdapter(model_type)
        self._schema_drift = validate_mode(schema_drift)
        self._fields = expected_fields(
            model_type, optional=optional_fields, verified=schema_verified
        )

    async def list(
        self,
        *,
        page_no: int = 1,
        num_of_rows: int = 100,
        response_type: str = "json",
        **filters: Any,
    ) -> StandardPage[T]:
        if page_no <= 0:
            raise DataGoKrValidationError("page_no must be greater than 0")
        if num_of_rows <= 0 or num_of_rows > DEFAULT_MAX_PAGE_SIZE:
            raise DataGoKrValidationError(
                f"num_of_rows must be between 1 and {DEFAULT_MAX_PAGE_SIZE}"
            )

        params = _request_params(
            page_no=page_no,
            num_of_rows=num_of_rows,
            response_type=response_type,
            filters=filters,
        )
        payload = pagination.parse_response(await self._transport.get(self.endpoint, params=params))
        body = _response_body(payload)
        header = _response_header(payload)
        _raise_for_error(header, payload)
        raw_items = _body_items(body)
        rows = [_normalize_keys(raw) for raw in raw_items]
        check_schema_drift(
            rows, endpoint=self.endpoint, fields=self._fields, mode=self._schema_drift
        )
        items: list[T] = []
        for raw, row in zip(raw_items, rows, strict=True):
            try:
                items.append(self._adapter.validate_python({**row, "raw": dict(raw)}))
            except ValidationError:
                continue
        if len(raw_items) >= MIN_ROWS_FOR_VALUE_KEYS and not items:
            # 기형 행 몇 개를 건너뛰는 것은 의도다. 행이 충분한 페이지 전체가 버려지면 형식이
            # 바뀐 것이고, 빈 페이지로 내면 iter_pages가 그 자리에서 순회를 조용히 끝낸다.
            # 행 1~2개(마지막 페이지 등)는 기형 행일 수 있어 기존대로 건너뛴다.
            raise ResponseParseError(
                f"{self.endpoint}: every row on page {page_no} failed validation"
            )
        raw_total_count = pagination.first(body, "totalCount", "total_count")
        declared_total = pagination.optional_int_value(raw_total_count)
        if not raw_items and declared_total and declared_total > (page_no - 1) * num_of_rows:
            # 선언 건수로는 이 페이지에 행이 있어야 한다 — items 구조가 바뀌었거나 비었다.
            raise ResponseParseError(
                f"{self.endpoint}: totalCount {declared_total} but page {page_no} has no items"
            )
        page = StandardPage[T](
            total_count=pagination.int_value(raw_total_count, len(items)),
            page_no=pagination.int_value(pagination.first(body, "pageNo", "page_no"), page_no),
            num_of_rows=pagination.int_value(
                pagination.first(body, "numOfRows", "num_of_rows"), num_of_rows
            ),
            items=items,
        )
        setattr(page, "total_count_known", raw_total_count is not None)  # noqa: B010
        return page

    def iter_pages(
        self,
        *,
        num_of_rows: int = DEFAULT_MAX_PAGE_SIZE,
        max_pages: int | None = DEFAULT_MAX_PAGES,
        **filters: Any,
    ) -> AsyncIterator[StandardPage[T]]:
        return pagination.iter_pages(
            self.list, num_of_rows=num_of_rows, max_pages=max_pages, filters=filters
        )

    def iter_all(
        self,
        *,
        num_of_rows: int = DEFAULT_MAX_PAGE_SIZE,
        max_pages: int | None = DEFAULT_MAX_PAGES,
        **filters: Any,
    ) -> AsyncIterator[T]:
        return pagination.iter_all(
            self.iter_pages, num_of_rows=num_of_rows, max_pages=max_pages, filters=filters
        )


class StandardFileBackedService(StandardOpenApiService[T]):
    """Open API와 포털 공개 파일(서비스키 불필요)을 함께 가진 표준데이터 service.

    파일 전송은 ``DataGoKrClient``가 서비스키 없이 만든 ``public_transport``다. 운영 키가 Open
    API에서 403(활용신청 없음)을 받아도 파일은 받는다.
    """

    def __init__(
        self,
        *,
        transport: AsyncTransport,
        endpoint: str,
        model_type: type[T],
        file_spec: StandardFileSpec,
        public_transport: AsyncTransport | None = None,
        schema_drift: SchemaDriftMode = "raise",
        optional_fields: Iterable[str] = (),
    ) -> None:
        self._public_transport = public_transport
        self._file_spec = file_spec
        super().__init__(
            transport=transport,
            endpoint=endpoint,
            model_type=model_type,
            schema_drift=schema_drift,
            optional_fields=optional_fields,
        )

    def _file(self) -> StandardFileSource[T]:
        if self._public_transport is None:
            raise RuntimeError("public file transport is required; use DataGoKrClient")
        return StandardFileSource(
            transport=self._public_transport,
            spec=self._file_spec,
            model_type=self._model_type,
            schema_drift=self._schema_drift,
        )

    def iter_file_pages(
        self, *, num_of_rows: int = 10_000, max_pages: int | None = None,
    ) -> AsyncIterator[StandardPage[T]]:
        """포털 공개 파일 전체(서비스키 불필요). 짧은·기형 파일은 거부한다."""
        return self._file().iter_pages(num_of_rows=num_of_rows, max_pages=max_pages)

    def iter_file_all(
        self, *, num_of_rows: int = 10_000, max_pages: int | None = None,
    ) -> AsyncIterator[T]:
        return self._file().iter_all(num_of_rows=num_of_rows, max_pages=max_pages)


class MuseumArtGalleryService(StandardFileBackedService[PublicMuseumArtGallery]):
    def __init__(
        self,
        *,
        transport: AsyncTransport,
        public_transport: AsyncTransport | None = None,
        schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        super().__init__(
            transport=transport,
            endpoint=MUSEUM_ART_GALLERY_ENDPOINT,
            model_type=PublicMuseumArtGallery,
            file_spec=MUSEUM_ART_GALLERY_FILE,
            public_transport=public_transport,
            schema_drift=schema_drift,
        )


class ParkingLotService(StandardFileBackedService[PublicParkingLot]):
    def __init__(
        self,
        *,
        transport: AsyncTransport,
        public_transport: AsyncTransport | None = None,
        schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        super().__init__(
            transport=transport,
            endpoint=PARKING_LOT_ENDPOINT,
            model_type=PublicParkingLot,
            file_spec=PARKING_LOT_FILE,
            public_transport=public_transport,
            schema_drift=schema_drift,
        )


class TouristAttractionService(StandardFileBackedService[PublicTouristAttraction]):
    def __init__(
        self,
        *,
        transport: AsyncTransport,
        public_transport: AsyncTransport | None = None,
        schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        super().__init__(
            transport=transport,
            endpoint=TOURIST_ATTRACTION_ENDPOINT,
            model_type=PublicTouristAttraction,
            file_spec=TOURIST_ATTRACTION_FILE,
            public_transport=public_transport,
            schema_drift=schema_drift,
        )


class SpecialStreetService(StandardFileBackedService[PublicSpecialStreet]):
    def __init__(
        self,
        *,
        transport: AsyncTransport,
        public_transport: AsyncTransport | None = None,
        schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        super().__init__(
            transport=transport,
            endpoint=SPECIAL_STREET_ENDPOINT,
            model_type=PublicSpecialStreet,
            file_spec=SPECIAL_STREET_FILE,
            public_transport=public_transport,
            schema_drift=schema_drift,
            optional_fields=_MARKET_OPEN_API_OPTIONAL,
        )


class TraditionalMarketService(StandardFileBackedService[PublicTraditionalMarket]):
    def __init__(
        self,
        *,
        transport: AsyncTransport,
        public_transport: AsyncTransport | None = None,
        schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        super().__init__(
            transport=transport,
            endpoint=TRADITIONAL_MARKET_ENDPOINT,
            model_type=PublicTraditionalMarket,
            file_spec=TRADITIONAL_MARKET_FILE,
            public_transport=public_transport,
            schema_drift=schema_drift,
            optional_fields=_MARKET_OPEN_API_OPTIONAL,
        )


class CityParkService(StandardFileBackedService[PublicCityPark]):
    """전국도시공원정보표준데이터(15012890). Open API는 키마다 활용신청이 필요하다."""

    def __init__(
        self,
        *,
        transport: AsyncTransport,
        public_transport: AsyncTransport | None = None,
        schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        super().__init__(
            transport=transport,
            endpoint=CITY_PARK_ENDPOINT,
            model_type=PublicCityPark,
            file_spec=CITY_PARK_FILE,
            public_transport=public_transport,
            schema_drift=schema_drift,
        )


class RuralExperienceVillageService(StandardFileBackedService[PublicRuralExperienceVillage]):
    """전국농어촌체험휴양마을표준데이터(15013113). Open API는 키마다 활용신청이 필요하다."""

    def __init__(
        self,
        *,
        transport: AsyncTransport,
        public_transport: AsyncTransport | None = None,
        schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        super().__init__(
            transport=transport,
            endpoint=RURAL_EXPERIENCE_VILLAGE_ENDPOINT,
            model_type=PublicRuralExperienceVillage,
            file_spec=RURAL_EXPERIENCE_VILLAGE_FILE,
            public_transport=public_transport,
            schema_drift=schema_drift,
        )


class RecreationForestService(StandardFileBackedService[PublicRecreationForest]):
    """전국휴양림표준데이터(15013111). Open API는 키마다 활용신청이 필요하다.

    2026-12-02 운영 키 두 개가 Open API에서 모두 403이었다 — 공개 파일(``iter_file_*``)을 쓴다.
    ``instt_nm``(제공기관명)은 공개 파일에만 있어 Open API 형식 변경 검사에서 뺀다.
    """

    def __init__(
        self,
        *,
        transport: AsyncTransport,
        public_transport: AsyncTransport | None = None,
        schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        super().__init__(
            transport=transport,
            endpoint=RECREATION_FOREST_ENDPOINT,
            model_type=PublicRecreationForest,
            file_spec=RECREATION_FOREST_FILE,
            public_transport=public_transport,
            schema_drift=schema_drift,
            optional_fields=frozenset({"instt_nm"}),
        )


class CulturalFestivalService(StandardOpenApiService[PublicCulturalFestival]):
    def __init__(
        self, *, transport: AsyncTransport, schema_drift: SchemaDriftMode = "raise",
    ) -> None:
        super().__init__(
            transport=transport,
            endpoint=CULTURAL_FESTIVAL_ENDPOINT,
            model_type=PublicCulturalFestival,
            schema_drift=schema_drift,
        )


def _request_params(
    *,
    page_no: int,
    num_of_rows: int,
    response_type: str,
    filters: Mapping[str, Any],
) -> dict[str, Any]:
    params: dict[str, Any] = {
        "pageNo": page_no,
        "numOfRows": num_of_rows,
        "type": response_type,
    }
    for key, value in filters.items():
        if value not in (None, ""):
            params[key] = value
    return params


def _response_body(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    response = payload.get("response", payload)
    if isinstance(response, Mapping):
        body = response.get("body", response)
        if isinstance(body, Mapping):
            return body
    return {}


def _response_header(payload: Mapping[str, Any]) -> Mapping[str, Any]:
    response = payload.get("response", payload)
    if isinstance(response, Mapping) and "header" in response:
        header = response["header"]
        if isinstance(header, Mapping):
            return header
    gateway = payload.get("OpenAPI_ServiceResponse")
    if isinstance(gateway, Mapping):
        header = gateway.get("cmmMsgHeader")
        if isinstance(header, Mapping):
            return header
    return {}


def _normalize_keys(raw: Mapping[str, Any]) -> dict[str, Any]:
    """대문자 snake 원천 키(``MANAGE_NO``)를 모델 필드명(``manage_no``)으로 맞춘다.

    도시공원 Open API 출력결과 명세는 다른 표준데이터와 달리 대문자 snake 항목명을 싣는다
    (2026-12-02 상세 화면 확인). camelCase 키는 그대로 둔다 — 원문은 ``raw``에 남는다.
    """
    return {
        (key.lower() if isinstance(key, str) and key.isupper() else key): value
        for key, value in raw.items()
    }


def _body_items(body: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    wrapper_keys = ("items", "item", "data", "row")
    items = pagination.first(body, *wrapper_keys)
    if isinstance(items, Mapping):
        if not items:
            return []
        if any(key in items for key in wrapper_keys):
            nested = pagination.first(items, *wrapper_keys)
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
        pagination.first(header, "resultCode", "result_code", "returnReasonCode")
    )
    message = (
        pagination.optional_str(
            pagination.first(header, "resultMsg", "result_msg", "returnAuthMsg")
        )
        or ""
    )
    if code in (None, "", "00", "NORMAL_CODE"):
        return
    if code == "03":
        return
    raise ApiErrorResponse(code=str(code), message=message, payload=dict(payload))
