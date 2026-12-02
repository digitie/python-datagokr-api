from __future__ import annotations

import json
from copy import deepcopy
from pathlib import Path
from typing import Any

import httpx
import pytest
import respx

from datagokr import DataGoKrClient
from datagokr.exceptions import ApiErrorResponse
from datagokr.services.standard_file import DATA_URL, HEADER_URL

_FIXTURE = json.loads(
    (Path(__file__).parent / "fixtures" / "standard_files.json").read_text(encoding="utf-8")
)


def _case(name: str, total: int | None = None) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    header = deepcopy(_FIXTURE[name]["header"])
    rows = deepcopy(_FIXTURE[name]["rows"])
    header["totalCount"] = len(rows) if total is None else total
    return header, rows


@respx.mock
async def test_market_file_is_keyless_paged_and_maps_upper_columns(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("DATA_GO_KR_SERVICE_KEY", "must-not-be-sent")
    header, rows = _case("traditional_market")
    respx.get(HEADER_URL).mock(
        side_effect=[httpx.Response(200, json=header), httpx.Response(200, json=header)]
    )
    respx.get(DATA_URL).mock(
        side_effect=[httpx.Response(200, json=rows[:2]), httpx.Response(200, json=rows[2:])]
    )
    async with DataGoKrClient(api_key="also-must-not-be-sent", max_rps=1000) as client:
        pages = [p async for p in client.traditional_market.iter_file_pages(num_of_rows=2)]

    assert [len(p.items) for p in pages] == [2, 1]
    assert [(p.page_no, p.total_count) for p in pages] == [(1, 3), (2, 3)]
    names = {item.mrkt_nm for page in pages for item in page.items}
    assert names == {"망원시장", "통인시장", "남대문시장"}
    mangwon = next(i for p in pages for i in p.items if i.mrkt_nm == "망원시장")
    assert mangwon.rdnmadr == "서울특별시 마포구 망원로8길 7"
    assert mangwon.latitude == pytest.approx(37.5571, abs=1e-3)
    assert mangwon.instt_nm  # 파일에만 있는 제공기관명
    assert mangwon.raw["MRKT_NM"] == "망원시장"
    assert len(respx.calls) == 4
    for call in respx.calls:
        assert "serviceKey" not in call.request.url.params
    data = [c.request for c in respx.calls if c.request.url.path.endswith("standard.json")]
    assert [r.url.params["page"] for r in data] == ["1", "2"]
    assert data[0].url.params["publicDataPk"] == "15012894"
    assert data[0].url.params.get_list("colNmList") == header["tableVO"]["colNmList"]
    assert client.closed and client._public_transport._closed


@respx.mock
async def test_special_street_file_is_keyless_too() -> None:
    header, rows = _case("special_street")
    respx.get(HEADER_URL).respond(200, json=header)
    respx.get(DATA_URL).respond(200, json=rows)
    async with DataGoKrClient(api_key="unused", max_rps=1000) as client:
        items = [i async for i in client.special_street.iter_file_all()]
    assert [i.stret_nm for i in items] == [r["STRET_NM"] for r in rows]
    assert all(i.raw for i in items)
    assert respx.calls[0].request.url.params["pk"] == "15017322"


@pytest.mark.parametrize("encode", ["utf-8-sig", "cp949"])
@respx.mock
async def test_file_decodes_bom_and_cp949(encode: str) -> None:
    header, rows = _case("traditional_market")
    body = json.dumps(rows, ensure_ascii=False).encode(encode)
    respx.get(HEADER_URL).respond(200, content=json.dumps(header).encode(encode))
    respx.get(DATA_URL).respond(200, content=body)
    async with DataGoKrClient(max_rps=1000) as client:
        items = [i async for i in client.traditional_market.iter_file_all()]
    assert [i.mrkt_nm for i in items] == [r["MRKT_NM"] for r in rows]


@pytest.mark.parametrize("total", [0, 50_000, 50_001, True, "3"])
@respx.mock
async def test_reject_empty_or_download_capped_total(total: Any) -> None:
    header, _ = _case("traditional_market")
    header["totalCount"] = total
    respx.get(HEADER_URL).respond(200, json=header)
    async with DataGoKrClient(max_rps=1000) as client:
        with pytest.raises(ApiErrorResponse, match="FILE_TOTAL_INVALID_OR_LIMITED"):
            [i async for i in client.traditional_market.iter_file_all()]


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("publicDataPk", "15017322"),
        ("svcTableNm", "tn_pubr_prkplce_info_svc"),
        ("colNmList", ["MRKT_NM", "RDNMADR"]),
    ],
)
@respx.mock
async def test_reject_wrong_dataset_or_columns(field: str, value: Any) -> None:
    header, _ = _case("traditional_market")
    header["tableVO"][field] = value
    respx.get(HEADER_URL).respond(200, json=header)
    async with DataGoKrClient(max_rps=1000) as client:
        with pytest.raises(ApiErrorResponse, match="FILE_COLUMNS_INVALID"):
            [i async for i in client.traditional_market.iter_file_all()]


@respx.mock
async def test_short_page_is_rejected_not_published() -> None:
    header, rows = _case("traditional_market", total=1393)
    respx.get(HEADER_URL).respond(200, json=header)
    respx.get(DATA_URL).respond(200, json=rows)  # 1,393건 선언에 3건
    async with DataGoKrClient(max_rps=1000) as client:
        with pytest.raises(ApiErrorResponse, match="FILE_PAGE_INCOMPLETE"):
            [i async for i in client.traditional_market.iter_file_all()]


@respx.mock
async def test_free_form_numbers_keep_the_row() -> None:
    header, rows = _case("special_street")
    rows[1]["STOR_NUMBER"] = "약 30"
    rows[1]["STRET_LT"] = "1.2km"
    respx.get(HEADER_URL).respond(200, json=header)
    respx.get(DATA_URL).respond(200, json=rows)
    async with DataGoKrClient(max_rps=1000) as client:
        items = [i async for i in client.special_street.iter_file_all()]
    assert len(items) == 3
    assert items[1].stor_number is None and items[1].stret_lt is None
    assert items[1].raw["STOR_NUMBER"] == "약 30"


@respx.mock
async def test_invalid_row_rejects_the_whole_file() -> None:
    header, rows = _case("special_street")
    rows[1]["REFERENCE_DATE"] = {"nested": "not a date"}
    respx.get(HEADER_URL).respond(200, json=header)
    respx.get(DATA_URL).respond(200, json=rows)
    async with DataGoKrClient(max_rps=1000) as client:
        with pytest.raises(ApiErrorResponse, match="FILE_ROW_INVALID"):
            [i async for i in client.special_street.iter_file_all()]


@respx.mock
async def test_unknown_dataset_error_body_is_reported() -> None:
    respx.get(HEADER_URL).respond(200, json={"error": "해당 표준데이터셋이 존재하지 않습니다."})
    async with DataGoKrClient(max_rps=1000) as client:
        with pytest.raises(ApiErrorResponse, match="존재하지 않습니다"):
            [i async for i in client.traditional_market.iter_file_all()]


@respx.mock
async def test_html_data_page_is_rejected() -> None:
    header, _ = _case("traditional_market")
    respx.get(HEADER_URL).respond(200, json=header)
    respx.get(DATA_URL).respond(200, content=b"<!doctype html><html></html>")
    async with DataGoKrClient(max_rps=1000) as client:
        with pytest.raises(ApiErrorResponse, match="FILE_PAGE_INVALID"):
            [i async for i in client.traditional_market.iter_file_all()]


@respx.mock
async def test_page_limit_and_bounds() -> None:
    header, _ = _case("traditional_market", total=1393)
    respx.get(HEADER_URL).respond(200, json=header)
    async with DataGoKrClient(max_rps=1000) as client:
        with pytest.raises(ApiErrorResponse, match="FILE_PAGE_LIMIT"):
            [i async for i in client.traditional_market.iter_file_all(num_of_rows=500, max_pages=2)]
        with pytest.raises(ValueError, match="page bounds"):
            [i async for i in client.traditional_market.iter_file_all(num_of_rows=0)]


@respx.mock
async def test_metadata_change_during_download_is_rejected() -> None:
    header, rows = _case("traditional_market")
    changed = deepcopy(header)
    changed["tableVO"]["colNmList"] = [*header["tableVO"]["colNmList"], "INSTT_CODE"]
    respx.get(HEADER_URL).mock(
        side_effect=[httpx.Response(200, json=header), httpx.Response(200, json=changed)]
    )
    respx.get(DATA_URL).respond(200, json=rows)
    async with DataGoKrClient(max_rps=1000) as client:
        with pytest.raises(ApiErrorResponse, match="FILE_METADATA_CHANGED"):
            [i async for i in client.traditional_market.iter_file_all()]


def test_service_without_public_transport_refuses_file() -> None:
    from datagokr.services import TraditionalMarketService

    class _Null:
        async def get(self, path: str, params: dict[str, Any] | None = None) -> bytes:
            raise AssertionError

        async def aclose(self) -> None:
            pass

    with pytest.raises(RuntimeError, match="public file transport"):
        TraditionalMarketService(transport=_Null()).iter_file_pages()


@pytest.mark.parametrize(
    ("name", "pk", "key_column", "key_field"),
    [
        ("parking", "15012896", "PRKPLCE_NO", "prkplce_no"),
        ("museum_art", "15017323", "FCLTY_NM", "fclty_nm"),
        ("tourist_attraction", "15021141", "TRRSRT_NM", "trrsrt_nm"),
        ("city_park", "15012890", "MANAGE_NO", "manage_no"),
        ("rural_experience_village", "15013113", "EXPRN_VILAGE_NM", "exprn_vilage_nm"),
        ("recreation_forest", "15013111", "RCRFRST_NM", "rcrfrst_nm"),
    ],
)
@respx.mock
async def test_parking_museum_tourist_files_are_keyless(
    monkeypatch: pytest.MonkeyPatch, name: str, pk: str, key_column: str, key_field: str,
) -> None:
    """주차장·박물관미술관·관광지도 Open API 활용신청 없이 포털 공개 파일로 받는다(2026-11-10)."""
    monkeypatch.setenv("DATA_GO_KR_SERVICE_KEY", "must-not-be-sent")
    header, rows = _case(name)
    respx.get(HEADER_URL).respond(200, json=header)
    respx.get(DATA_URL).respond(200, json=rows)
    async with DataGoKrClient(api_key="also-must-not-be-sent", max_rps=1000) as client:
        items = [i async for i in getattr(client, name).iter_file_all()]

    assert [getattr(i, key_field) for i in items] == [r[key_column] for r in rows]
    assert all(i.raw[key_column] == getattr(i, key_field) for i in items)
    assert all(i.latitude is not None for i in items)
    assert respx.calls[0].request.url.params["pk"] == pk
    data = [c.request for c in respx.calls if c.request.url.path.endswith("standard.json")]
    assert data[0].url.params["publicDataPk"] == pk
    assert data[0].url.params["svcTableNm"] == header["tableVO"]["svcTableNm"]
    for call in respx.calls:
        assert "serviceKey" not in call.request.url.params


@respx.mock
async def test_parking_file_maps_numbers_and_blank_strings() -> None:
    header, rows = _case("parking")
    respx.get(HEADER_URL).respond(200, json=header)
    respx.get(DATA_URL).respond(200, json=rows)
    async with DataGoKrClient(max_rps=1000) as client:
        items = [i async for i in client.parking.iter_file_all()]
    first = items[0]
    assert first.prkcmprt == int(rows[0]["PRKCMPRT"])
    assert first.latitude == pytest.approx(float(rows[0]["LATITUDE"]))
    assert first.reference_date is not None
    assert rows[0]["RDNMADR"] == "" and first.rdnmadr is None


@respx.mock
async def test_parking_file_rejects_another_datasets_header() -> None:
    header, _ = _case("parking")
    header["tableVO"]["svcTableNm"] = "tn_pubr_public_trrsrt_svc"
    respx.get(HEADER_URL).respond(200, json=header)
    async with DataGoKrClient(max_rps=1000) as client:
        with pytest.raises(ApiErrorResponse, match="FILE_COLUMNS_INVALID"):
            [i async for i in client.parking.iter_file_all()]


@respx.mock
async def test_city_park_file_maps_area_dates_and_facilities() -> None:
    """도시공원 파일(15012890): 면적은 float, 빈 지정고시일은 None, 시설 원문은 그대로."""
    header, rows = _case("city_park")
    respx.get(HEADER_URL).respond(200, json=header)
    respx.get(DATA_URL).respond(200, json=rows)
    async with DataGoKrClient(max_rps=1000) as client:
        items = [i async for i in client.city_park.iter_file_all()]
    first = items[0]
    assert first.park_nm == rows[0]["PARK_NM"]
    assert first.park_se == rows[0]["PARK_SE"]
    assert first.park_ar == pytest.approx(float(rows[0]["PARK_AR"]))
    assert first.appn_ntfc_date is not None
    assert first.mvm_fclty == rows[0]["MVM_FCLTY"]
    assert first.instt_nm == rows[0]["INSTT_NM"]
    blank = next(i for i in items if i.raw["APPN_NTFC_DATE"] == "")
    assert blank.appn_ntfc_date is None
    assert all(i.reference_date is not None for i in items)


@respx.mock
async def test_rural_village_file_maps_region_programs_and_area() -> None:
    """농어촌체험휴양마을 파일(15013113): 시도·시군구·체험 원문, 빈 면적은 None."""
    header, rows = _case("rural_experience_village")
    respx.get(HEADER_URL).respond(200, json=header)
    respx.get(DATA_URL).respond(200, json=rows)
    async with DataGoKrClient(max_rps=1000) as client:
        items = [i async for i in client.rural_experience_village.iter_file_all()]
    assert [i.ctprvn_nm for i in items] == [r["CTPRVN_NM"] for r in rows]
    assert [i.signgu_nm for i in items] == [r["SIGNGU_NM"] for r in rows]
    assert [i.exprn_cn for i in items] == [r["EXPRN_CN"] for r in rows]
    assert all(i.appn_date is not None for i in items)
    for item, row in zip(items, rows, strict=True):
        if row["EXPRN_AR"]:
            assert item.exprn_ar == pytest.approx(float(row["EXPRN_AR"]))
        else:
            assert item.exprn_ar is None
        assert (item.homepage_url or "") == row["HOMEPAGE_URL"]


@respx.mock
async def test_recreation_forest_file_maps_phone_facilities_area_and_blanks() -> None:
    """휴양림 파일(15013111): 2026-12-02 실측 행.

    전화는 ``TELEPHONE_NUMBER``·주요시설은 ``MAIN_FCLTY_NM``·면적은 ``RCRFRST_AR``다(Open API
    시절 krforest 파서가 읽던 ``phoneNumber``·``mstrFclty``·``rcrfrstFcltyAr``가 아니다).
    빈 전화·수용인원은 None, ``INSTT_CODE``는 제공기관 코드 그대로다.
    """
    header, rows = _case("recreation_forest")
    respx.get(HEADER_URL).respond(200, json=header)
    respx.get(DATA_URL).respond(200, json=rows)
    async with DataGoKrClient(max_rps=1000) as client:
        items = [i async for i in client.recreation_forest.iter_file_all()]

    chuncheon, simcheon, hampyeong = items
    assert chuncheon.rcrfrst_nm == "춘천숲자연휴양림"
    assert chuncheon.ctprvn_nm == "강원특별자치도"
    assert chuncheon.rcrfrst_type == "공유림"
    assert chuncheon.telephone_number == "033-264-1156"
    assert chuncheon.main_fclty_nm == "숲속의집+산림휴양관+글램핑장+야영장"
    assert chuncheon.rcrfrst_ar == pytest.approx(808043.0)
    assert chuncheon.aceptnc_co == 100
    assert chuncheon.admfee == "0"
    assert chuncheon.stayng_posbl_yn == "Y"
    assert chuncheon.rdnmadr == "강원특별자치도 춘천시 동산면 종자리로 224-104"
    assert chuncheon.latitude == pytest.approx(37.747732)
    assert chuncheon.longitude == pytest.approx(127.742503)
    assert chuncheon.reference_date is not None
    assert chuncheon.instt_code == "4181000"
    assert chuncheon.instt_nm == "강원특별자치도 춘천시"
    # 단위가 섞인 면적은 값 그대로 둔다(㎡로 보정하지 않는다).
    assert simcheon.rcrfrst_ar == pytest.approx(159.0)
    assert hampyeong.telephone_number is None
    assert hampyeong.aceptnc_co is None
    assert hampyeong.stayng_posbl_yn == "N"
    assert hampyeong.raw["TELEPHONE_NUMBER"] == ""


@pytest.mark.parametrize(
    ("name", "column", "value", "field"),
    [
        ("tourist_attraction", "AR", "약 1,000", "ar"),
        ("tourist_attraction", "ACEPTNC_CO", "1000명", "aceptnc_co"),
        ("tourist_attraction", "APPN_DATE", "1995년", "appn_date"),
        ("city_park", "PARK_AR", "미상", "park_ar"),
        ("city_park", "APPN_NTFC_DATE", "2010.5.13.", "appn_ntfc_date"),
        ("rural_experience_village", "EXPRN_AR", "약 3ha", "exprn_ar"),
        ("rural_experience_village", "LATITUDE", "N/A", "latitude"),
        ("recreation_forest", "ACEPTNC_CO", "약 200명", "aceptnc_co"),
        ("recreation_forest", "RCRFRST_AR", "미상", "rcrfrst_ar"),
        ("recreation_forest", "REFERENCE_DATE", "2026년", "reference_date"),
    ],
)
@respx.mock
async def test_free_form_values_keep_the_row_in_new_files(
    name: str, column: str, value: str, field: str,
) -> None:
    """지자체 입력 숫자·날짜의 자유 표기 하나가 파일 전체를 거부하지 않는다(원문은 raw)."""
    header, rows = _case(name)
    rows[0][column] = value
    respx.get(HEADER_URL).respond(200, json=header)
    respx.get(DATA_URL).respond(200, json=rows)
    async with DataGoKrClient(max_rps=1000) as client:
        items = [i async for i in getattr(client, name).iter_file_all()]
    assert len(items) == len(rows)
    assert getattr(items[0], field) is None
    assert items[0].raw[column] == value


def test_client_exposes_new_standard_services_and_catalog() -> None:
    from datagokr import (
        CITY_PARK_ENDPOINT,
        RURAL_EXPERIENCE_VILLAGE_ENDPOINT,
        get_api_catalog_entry,
    )

    assert CITY_PARK_ENDPOINT == "tn_pubr_public_cty_park_info_api"
    assert RURAL_EXPERIENCE_VILLAGE_ENDPOINT == "tn_pubr_public_frhl_exprn_vilage_api"
    assert get_api_catalog_entry("city_park").service_attr == "city_park"
    village = get_api_catalog_entry("rural_experience_village")
    assert village.service_attr == "rural_experience_village"
    assert village.endpoint == RURAL_EXPERIENCE_VILLAGE_ENDPOINT


async def test_client_exposes_recreation_forest_service_and_catalog() -> None:
    from datagokr import (
        RECREATION_FOREST_ENDPOINT,
        PublicRecreationForest,
        RecreationForestService,
        get_api_catalog_entry,
    )
    from datagokr.services import RECREATION_FOREST_FILE

    assert RECREATION_FOREST_ENDPOINT == "tn_pubr_public_rcrfrst_api"
    assert RECREATION_FOREST_FILE.dataset_id == "15013111"
    assert RECREATION_FOREST_FILE.table_name == "tn_pubr_public_rcrfrst_svc"
    entry = get_api_catalog_entry("recreation_forest")
    assert entry.service_attr == "recreation_forest"
    assert entry.endpoint == RECREATION_FOREST_ENDPOINT
    async with DataGoKrClient() as client:
        assert isinstance(client.recreation_forest, RecreationForestService)
    assert PublicRecreationForest.model_fields["telephone_number"].alias == "telephoneNumber"
