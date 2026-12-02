"""원천 응답 형식 변경(schema drift) 감지 — 키 부재와 값 비어 있음을 구분한다."""

from __future__ import annotations

import json
import pickle
from copy import deepcopy
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from datagokr import DataGoKrClient, SchemaDriftError, SchemaDriftWarning
from datagokr._schema_drift import check_schema_drift, expected_fields
from datagokr.exceptions import ResponseParseError
from datagokr.models import (
    PublicCityPark,
    PublicMuseumArtGallery,
    PublicParkingLot,
    PublicRuralExperienceVillage,
    PublicSpecialStreet,
    PublicTouristAttraction,
    PublicTraditionalMarket,
    TagoBusCity,
    TagoBusClass,
    TagoBusTerminal,
    TagoBusTimetable,
    TagoTrainCity,
    TagoTrainClass,
    TagoTrainStation,
    TagoTrainTimetable,
)
from datagokr.services import (
    TRADITIONAL_MARKET_ENDPOINT,
    AgriWeatherService,
    CityParkService,
    CulturalFestivalService,
    KwaterSluiceService,
    MuseumArtGalleryService,
    ParkingLotService,
    RuralExperienceVillageService,
    SpecialStreetService,
    StandardOpenApiService,
    TagoExpressBusService,
    TagoIntercityBusService,
    TagoTrainService,
    TouristAttractionService,
    TraditionalMarketService,
)
from datagokr.services.standard_file import DATA_URL, HEADER_URL

_LIVE = Path(__file__).resolve().parents[1] / "data" / "live_2026-12-02"
_FILES: dict[str, Any] = json.loads((_LIVE / "standard_files.json").read_text("utf-8"))
_TAGO: dict[str, Any] = json.loads((_LIVE / "tago.json").read_text("utf-8"))

_FILE_MODELS = {
    "traditional_market": PublicTraditionalMarket,
    "special_street": PublicSpecialStreet,
    "parking": PublicParkingLot,
    "museum_art": PublicMuseumArtGallery,
    "tourist_attraction": PublicTouristAttraction,
    "city_park": PublicCityPark,
    "rural_experience_village": PublicRuralExperienceVillage,
}
_TAGO_MODELS: dict[str, tuple[type[Any], tuple[str, ...]]] = {
    "exp_terminal": (TagoBusTerminal, ("city_name",)),
    "sub_terminal": (TagoBusTerminal, ()),
    "exp_city": (TagoBusCity, ()),
    "exp_grade": (TagoBusClass, ()),
    "exp_timetable": (TagoBusTimetable, ()),
    "train_city": (TagoTrainCity, ()),
    "train_class": (TagoTrainClass, ()),
    "train_station": (TagoTrainStation, ()),
    "train_timetable": (TagoTrainTimetable, ()),
}


class FakeTransport:
    def __init__(self, *responses: bytes) -> None:
        self.responses = list(responses)

    async def get(self, path: str, params: dict[str, Any] | None = None) -> bytes:
        return self.responses.pop(0)

    async def aclose(self) -> None:
        pass


def _standard_page(rows: list[dict[str, Any]], *, total: int | None = None) -> bytes:
    body: dict[str, Any] = {"pageNo": 1, "numOfRows": 10, "items": rows}
    body["totalCount"] = len(rows) if total is None else total
    return json.dumps(
        {"response": {"header": {"resultCode": "00", "resultMsg": "OK"}, "body": body}}
    ).encode()


def _tago_rows(name: str) -> list[dict[str, Any]]:
    item = _TAGO[name]["response"]["body"]["items"]["item"]
    return item if isinstance(item, list) else [item]


@pytest.mark.parametrize("name", sorted(_FILE_MODELS))
def test_live_file_rows_carry_every_model_field(name: str) -> None:
    """2026-12-02 공개 파일 7종 — 행이 모델 필드 키를 모두 싣는다(빈 값 포함)."""

    rows = [{key.lower(): value for key, value in row.items()} for row in _FILES[name]["rows"]]

    check_schema_drift(
        rows, endpoint=name, fields=expected_fields(_FILE_MODELS[name]), mode="raise"
    )


@pytest.mark.parametrize("name", sorted(_TAGO_MODELS))
def test_live_tago_rows_match_the_alias_table(name: str) -> None:
    """2026-12-02 TAGO 실제 응답 9종 — 고속버스 터미널만 도시명을 싣지 않는다."""

    model, optional = _TAGO_MODELS[name]

    check_schema_drift(
        _tago_rows(name),
        endpoint=name,
        fields=expected_fields(model, optional=optional),
        mode="raise",
    )


def test_express_terminals_lack_city_name_in_the_live_response() -> None:
    keys = {key for row in _tago_rows("exp_terminal") for key in row}

    assert keys == {"terminalId", "terminalNm"}


async def test_renamed_key_on_every_row_raises_with_unknown_keys_and_no_values() -> None:
    rows = [{**row} for row in json.loads(_market_page())["response"]["body"]["items"]]
    for row in rows:
        row["mrktNmV2"] = row.pop("mrktNm")
    # 승격(검증) 뒤의 표를 흉내 낸다 — 기본 전통시장 Open API 표는 미검증이라 경고만 낸다.
    service = StandardOpenApiService(
        transport=FakeTransport(_standard_page(rows)),
        endpoint=TRADITIONAL_MARKET_ENDPOINT,
        model_type=PublicTraditionalMarket,
        optional_fields={"instt_nm"},
        schema_verified=True,
    )

    with pytest.raises(SchemaDriftError) as caught:
        await service.list()

    error = caught.value
    assert error.verified
    assert isinstance(error, ResponseParseError)
    assert error.endpoint == "tn_pubr_public_trdit_mrkt_api"
    assert error.missing == {"mrkt_nm": ("mrktNm", "mrkt_nm")}
    assert error.unknown_keys == ("mrktNmV2",)
    assert "망원시장" not in str(error)


async def test_key_missing_on_some_rows_is_a_sparse_field() -> None:
    rows = [{**row} for row in json.loads(_market_page())["response"]["body"]["items"]]
    del rows[0]["homepageUrl"]
    service = TraditionalMarketService(transport=FakeTransport(_standard_page(rows)))

    page = await service.list()

    assert len(page.items) == len(rows)


async def test_present_key_with_empty_value_is_normal() -> None:
    rows = [{**row} for row in json.loads(_market_page())["response"]["body"]["items"]]
    for row in rows:
        row["useGcct"] = ""
    service = TraditionalMarketService(transport=FakeTransport(_standard_page(rows)))

    page = await service.list()

    assert all(item.use_gcct is None for item in page.items)


async def test_open_api_instt_nm_is_explicitly_optional_for_markets() -> None:
    """전통시장 Open API 출력결과 명세에는 instt_nm이 없다 — 검사하지 않는다."""

    rows = json.loads(_market_page())["response"]["body"]["items"]
    assert all("instt_nm" not in row for row in rows)
    service = TraditionalMarketService(transport=FakeTransport(_standard_page(rows)))

    page = await service.list()

    assert page.items[0].instt_nm is None


async def test_city_park_open_api_reads_upper_snake_keys() -> None:
    """도시공원 Open API 출력결과 명세는 대문자 snake 항목명이다 — 필드명으로 맞춘다."""

    file_rows = deepcopy(_FILES["city_park"]["rows"])
    service = CityParkService(transport=FakeTransport(_standard_page(file_rows)))

    page = await service.list()

    first = page.items[0]
    assert first.park_nm == file_rows[0]["PARK_NM"]
    assert first.manage_no == file_rows[0]["MANAGE_NO"]
    assert first.raw["PARK_NM"] == file_rows[0]["PARK_NM"]


async def test_warn_mode_returns_rows_and_warns() -> None:
    row = {name: "" for name in ("fstvlNm", "opar", "fstvlStartDate")}
    service = CulturalFestivalService(
        transport=FakeTransport(_standard_page([row])), schema_drift="warn"
    )

    with pytest.warns(SchemaDriftWarning, match="fstvl_end_date"):
        page = await service.list()

    assert len(page.items) == 1


def test_invalid_mode_is_rejected() -> None:
    with pytest.raises(ValueError, match="schema_drift"):
        DataGoKrClient(api_key="k", schema_drift="ignore")  # type: ignore[arg-type]


def test_drift_error_survives_pickle() -> None:
    error = SchemaDriftError(
        "endpoint", {"mrkt_nm": ("mrktNm", "mrkt_nm")}, ("mrktNmV2",), verified=False
    )

    restored = pickle.loads(pickle.dumps(error))

    assert restored.verified is False
    assert restored.missing == error.missing
    assert restored.unknown_keys == ("mrktNmV2",)
    assert str(restored) == str(error)


async def test_page_where_every_row_fails_validation_is_not_an_empty_page() -> None:
    rows = [{**row} for row in json.loads(_market_page())["response"]["body"]["items"]]
    for row in rows:
        row["mrktNm"] = {"unexpected": "object"}
    service = TraditionalMarketService(transport=FakeTransport(_standard_page(rows)))

    with pytest.raises(ResponseParseError, match="every row"):
        await service.list()


async def test_declared_total_without_items_is_not_an_empty_page() -> None:
    payload = json.loads(_standard_page([], total=5))
    payload["response"]["body"].pop("items")
    payload["response"]["body"]["rows_v2"] = []
    service = TraditionalMarketService(transport=FakeTransport(json.dumps(payload).encode()))

    with pytest.raises(ResponseParseError, match="totalCount 5"):
        await service.list()


async def test_past_the_end_page_is_still_empty() -> None:
    service = TraditionalMarketService(transport=FakeTransport(_standard_page([], total=5)))

    page = await service.list(page_no=2, num_of_rows=5)

    assert page.items == []


async def test_tago_reference_list_detects_renamed_key() -> None:
    rows = [
        {"cityCd": row["cityCode"], "cityName": row["cityName"]}
        for row in _tago_rows("exp_city")
    ]
    payload = deepcopy(_TAGO["exp_city"])
    payload["response"]["body"]["items"]["item"] = rows
    service = TagoExpressBusService(transport=FakeTransport(json.dumps(payload).encode()))

    with pytest.raises(SchemaDriftError) as caught:
        await service.city_list()

    assert caught.value.missing == {"city_code": ("cityCode", "city_code")}
    assert caught.value.unknown_keys == ("cityCd",)


@respx.mock
async def test_file_page_with_renamed_column_raises() -> None:
    header = deepcopy(_FILES["parking"]["header"])
    rows = deepcopy(_FILES["parking"]["rows"])
    header["totalCount"] = len(rows)
    for row in rows:
        row["PRKPLCE_NM_V2"] = row.pop("PRKPLCE_NM")
    respx.get(HEADER_URL).mock(return_value=httpx.Response(200, json=header))
    respx.get(DATA_URL).mock(return_value=httpx.Response(200, json=rows))

    async with DataGoKrClient(max_rps=1000) as client:
        with pytest.raises(SchemaDriftError) as caught:
            _ = [page async for page in client.parking.iter_file_pages()]

    assert caught.value.missing == {"prkplce_nm": ("prkplceNm", "prkplce_nm")}
    assert caught.value.unknown_keys[0] == "prkplce_nm_v2"


def _market_page() -> str:
    """전통시장 Open API 표본(명세 항목명).

    명세에 있는 ``instt_code``가 표본에는 없어 빈 값으로 채운다.
    """
    path = Path(__file__).parent / "fixtures" / "traditional_market_page.json"
    payload = json.loads(path.read_text(encoding="utf-8"))
    for row in payload["response"]["body"]["items"]:
        row.setdefault("instt_code", "")
    return json.dumps(payload, ensure_ascii=False)


UNVERIFIED_SERVICES = (
    MuseumArtGalleryService,
    ParkingLotService,
    TouristAttractionService,
    CulturalFestivalService,
    SpecialStreetService,
    TraditionalMarketService,
    CityParkService,
    RuralExperienceVillageService,
)
"""운영 키 403으로 실제 응답을 확인하지 못한 표준데이터 Open API(2026-12-02). 승격 절차는
``datagokr._schema_drift`` 모듈 문서."""


@pytest.mark.parametrize("service_type", UNVERIFIED_SERVICES)
def test_unverified_open_api_tables_are_marked(service_type: type[Any]) -> None:
    service = service_type(transport=FakeTransport())

    assert service._fields.verified is False


def test_unverified_and_verified_openapi_facades() -> None:
    transport = FakeTransport()
    agri = AgriWeatherService(transport=transport)
    kwater = KwaterSluiceService(transport=transport)
    express = TagoExpressBusService(transport=transport)
    intercity = TagoIntercityBusService(transport=transport)
    train = TagoTrainService(transport=transport)

    assert agri.observation_stations._fields.verified is False
    for endpoint in (kwater.hourly, kwater.ten_minutes, kwater.daily):
        assert endpoint._fields.verified is False
    for endpoint in (express.terminals, express.timetables, intercity.terminals,
                     train.stations, train.timetables):
        assert endpoint._fields.verified is True


async def test_unverified_table_only_warns_even_in_raise_mode() -> None:
    rows = [{**row} for row in json.loads(_market_page())["response"]["body"]["items"]]
    for row in rows:
        row["mrktNmV2"] = row.pop("mrktNm")
    service = TraditionalMarketService(transport=FakeTransport(_standard_page(rows)))

    with pytest.warns(SchemaDriftWarning, match=r"unverified table.*mrkt_nm"):
        page = await service.list()

    assert page.items and all(item.mrkt_nm is None for item in page.items)

