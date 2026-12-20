from __future__ import annotations

import asyncio
import csv
import io
import json
from collections.abc import AsyncIterator, Mapping
from dataclasses import dataclass
from datetime import date
from tempfile import TemporaryFile
from threading import Event
from typing import Any, BinaryIO

from pydantic import TypeAdapter

from datagokr.config import DEFAULT_MAX_PAGE_SIZE
from datagokr.exceptions import (
    ApiErrorResponse,
    ResponseParseError,
    UnknownDatasetError,
    ValidationError,
)
from datagokr.models import PublicFileDataRecord, StandardPage
from datagokr.transport import AsyncTransport, download_into

ODCLOUD_BASE_URL = "https://api.odcloud.kr/api"


_METADATA_LIMIT = 256 * 1024
_CSV_LIMITS = {
    "datagokr_parking_facilities": 48 << 20,
    "datagokr_river_museums": 1 << 20,
    "datagokr_eutteum_villages": 1 << 20,
    "datagokr_rural_villages": 4 << 20,
    "datagokr_visiting_breweries": 1 << 20,
}
_BATCH = 128


@dataclass(frozen=True, slots=True)
class FileDataCatalogEntry:
    slug: str
    title: str
    provider: str
    public_data_pk: str
    public_data_detail_pk: str
    detail_url: str
    row_count: int | None = None
    update_cycle: str | None = None
    modified_on: date | None = None
    next_expected_on: date | None = None
    license_note: str | None = None
    freshness_note: str | None = None
    tags: tuple[str, ...] = ()
    csv_columns: tuple[str, ...] = ()

    @property
    def endpoint_url(self) -> str:
        return (
            f"{ODCLOUD_BASE_URL}/{self.public_data_pk}/v1/"
            f"{self.public_data_detail_pk}"
        )


FILE_DATASETS: dict[str, FileDataCatalogEntry] = {
    "datagokr_seoul_bookstores": FileDataCatalogEntry(
        slug="datagokr_seoul_bookstores",
        title="서울특별시_책방(서점) 현황정보",
        provider="서울특별시",
        public_data_pk="15084328",
        public_data_detail_pk="uddi:d1c4d312-ae19-46bd-b850-a075d7183818",
        detail_url="https://www.data.go.kr/data/15084328/fileData.do",
        row_count=555,
        update_cycle="수시 (1회성 데이터)",
        modified_on=date(2025, 12, 2),
        license_note="제3자 권리 포함: 저작권 표시 / 공공누리 제1유형",
        freshness_note=(
            "data.go.kr는 기관 자체 URL을 가리키며, 서울 열린데이터광장 원천은 "
            "2026-06-12 확인 시 서비스 종료 안내가 함께 노출된다."
        ),
        tags=("bookstore", "seoul", "culture", "curated"),
    ),
    "datagokr_gyeonggi_muslim_friendly_restaurants": FileDataCatalogEntry(
        slug="datagokr_gyeonggi_muslim_friendly_restaurants",
        title="경기관광공사_경기도 무슬림 친화 음식점",
        provider="경기관광공사",
        public_data_pk="15099378",
        public_data_detail_pk="uddi:4dcf0fa7-1e62-47b1-b4ec-f7d605f6dee5",
        detail_url="https://www.data.go.kr/data/15099378/fileData.do",
        row_count=51,
        update_cycle="수시 (1회성 데이터)",
        modified_on=date(2025, 9, 23),
        license_note="이용허락범위 제한 없음",
        freshness_note=(
            "2024년 5월 기준 조사 자료이며 서비스 수준, 할랄 인증 여부를 "
            "보장하지 않는다는 원천 한계가 있다."
        ),
        tags=("restaurant", "muslim-friendly", "gyeonggi", "curated"),
    ),
    "datagokr_ansan_world_restaurants": FileDataCatalogEntry(
        slug="datagokr_ansan_world_restaurants",
        title="경기도 안산시_세계맛집(안산맛집)",
        provider="경기도 안산시",
        public_data_pk="15152605",
        public_data_detail_pk="uddi:565415a5-1323-4317-8bc6-b5c914cbd7ec",
        detail_url="https://www.data.go.kr/data/15152605/fileData.do",
        row_count=44,
        update_cycle="수시 (1회성 데이터)",
        modified_on=date(2025, 11, 20),
        license_note="이용허락범위 제한 없음",
        freshness_note="데이터 미수집으로 인한 공백 데이터가 존재한다는 원천 한계가 있다.",
        tags=("restaurant", "world-food", "ansan", "curated"),
    ),
    "datagokr_jeju_local_restaurants": FileDataCatalogEntry(
        slug="datagokr_jeju_local_restaurants",
        title="제주특별자치도_향토음식점지정현황",
        provider="제주특별자치도",
        public_data_pk="15043695",
        public_data_detail_pk="uddi:568145a3-53dc-4acb-8e37-947ed3efb6b4_201911221416",
        detail_url="https://www.data.go.kr/data/15043695/fileData.do?recommendDataYn=Y",
        row_count=62,
        update_cycle="연간",
        modified_on=date(2025, 11, 20),
        next_expected_on=date(2026, 11, 20),
        license_note="이용허락범위 제한 없음",
        freshness_note="연락처 휴대전화번호는 개인정보로 미공개된다.",
        tags=("restaurant", "local-food", "jeju", "curated"),
    ),
    "datagokr_parking_facilities": FileDataCatalogEntry(
        slug="datagokr_parking_facilities",
        title="한국교통안전공단_주차장시설정보",
        provider="한국교통안전공단",
        public_data_pk="15134478",
        public_data_detail_pk="uddi:a2a0e500-8643-47e7-aa28-ef44b70c3ab9",
        detail_url="https://www.data.go.kr/data/15134478/fileData.do",
        row_count=222709,
        update_cycle="수시 (1회성 데이터)",
        modified_on=date(2026, 9, 18),
        license_note="이용허락범위 제한 없음",
        freshness_note="파일 기준일 20230510",
        csv_columns=(
            "주차장 관리번호",
            "주차장명",
            "주차장 주소",
            "주차장 폐지일자",
            "주차장 입구위치 위도",
            "주차장 입구위치 경도",
            "주차장의 총 주차구획 수",
        ),
    ),
    "datagokr_river_museums": FileDataCatalogEntry(
        slug="datagokr_river_museums",
        title="한국수자원공사_강문화관 정보",
        provider="한국수자원공사",
        public_data_pk="15006197",
        public_data_detail_pk="uddi:2b46f760-15a2-4afd-92f4-9c15de3222c3",
        detail_url="https://www.data.go.kr/data/15006197/fileData.do",
        row_count=5,
        update_cycle="수시 (1회성 데이터)",
        modified_on=date(2025, 8, 14),
        license_note="이용허락범위 제한 없음",
        freshness_note="파일 기준일 20240913",
        csv_columns=(
            "문화관명",
            "구간명",
            "주소",
            "전화번호",
            "운영시간",
            "주요시설",
        ),
    ),
    "datagokr_eutteum_villages": FileDataCatalogEntry(
        slug="datagokr_eutteum_villages",
        title="한국농어촌공사_농촌체험휴양마을 으뜸촌 정보",
        provider="한국농어촌공사",
        public_data_pk="15117119",
        public_data_detail_pk="uddi:b7f4bc1e-4388-4516-8213-996dcc6eabdf",
        detail_url="https://www.data.go.kr/data/15117119/fileData.do",
        row_count=66,
        update_cycle="연간",
        modified_on=date(2026, 9, 1),
        license_note="이용허락범위 제한 없음",
        freshness_note="파일 기준일 20251231",
        csv_columns=(
            "시도",
            "시군",
            "마을명",
            "심사연도",
            "주소",
        ),
    ),
    "datagokr_rural_villages": FileDataCatalogEntry(
        slug="datagokr_rural_villages",
        title="한국농어촌공사_농어촌체험휴양마을",
        provider="한국농어촌공사",
        public_data_pk="15132811",
        public_data_detail_pk="uddi:7224f24b-ba54-4d6c-abf8-eb975e8782cf",
        detail_url="https://www.data.go.kr/data/15132811/fileData.do",
        row_count=1099,
        update_cycle="수시 (1회성 데이터)",
        modified_on=date(2026, 9, 1),
        license_note="이용허락범위 제한 없음",
        freshness_note="파일 기준일 20230512",
        csv_columns=(
            "체험마을명",
            "시도명",
            "시군구명",
            "체험프로그램구분",
            "체험프로그램명",
            "소재지도로명주소",
            "소재지지번주소",
            "위도",
            "경도",
        ),
    ),
    "datagokr_visiting_breweries": FileDataCatalogEntry(
        slug="datagokr_visiting_breweries",
        title="한국농수산식품유통공사_찾아가는양조장정보",
        provider="한국농수산식품유통공사",
        public_data_pk="15048756",
        public_data_detail_pk="uddi:2caac36c-132b-4407-bc3c-fdb0eb6175e6",
        detail_url="https://www.data.go.kr/data/15048756/fileData.do",
        row_count=64,
        update_cycle="연간",
        modified_on=date(2026, 8, 19),
        license_note="이용허락범위 제한 없음",
        freshness_note="파일 기준일 20260731",
        csv_columns=(
            "상호명",
            "주소",
            "주종",
            "홈페이지",
            "양조장상시방문가능여부",
            "양조장예약방문가능여부",
            "양조장선정유효기간년도",
        ),
    ),
}


def get_file_dataset(slug: str) -> FileDataCatalogEntry:
    try:
        return FILE_DATASETS[slug]
    except KeyError:
        raise UnknownDatasetError(f"unknown data.go.kr file dataset: {slug}") from None


class FileDataService:
    """data.go.kr 파일데이터 자동변환 API와 포털 공개 CSV의 원본 행 조회."""

    def __init__(
        self, *, transport: AsyncTransport, public_transport: AsyncTransport | None = None
    ) -> None:
        self._public_transport = public_transport
        self._transport = transport
        self._adapter: TypeAdapter[PublicFileDataRecord] = TypeAdapter(
            PublicFileDataRecord
        )

    async def iter_file_all(self, dataset: str) -> AsyncIterator[PublicFileDataRecord]:
        """등록된 판의 포털 공개 CSV를 검증한 뒤 서비스키 없이 전량 순회한다."""
        entry = get_file_dataset(dataset)
        if not entry.csv_columns:
            raise ValidationError(f"no verified public CSV for {dataset}")
        if self._public_transport is None:
            raise RuntimeError("public file transport is required; use DataGoKrClient")

        response = io.BytesIO()
        await download_into(
            self._public_transport,
            "https://www.data.go.kr/tcs/dss/selectFileDataDownload.do",
            sink=response,
            limit=_METADATA_LIMIT,
            params={
                "publicDataPk": entry.public_data_pk,
                "publicDataDetailPk": entry.public_data_detail_pk,
                "atchFileId": "",
                "fileDetailSn": "1",
                "publicDataTyCode": "PR0051",
            },
        )
        metadata = _parse_response(response.getvalue())
        info = metadata.get("dataSetFileDetailInfo")
        file_id = metadata.get("atchFileId")
        if (
            metadata.get("status") is not True
            or not isinstance(info, dict)
            or info.get("publicDataPk") != entry.public_data_pk
            or info.get("publicDataDetailPk") != entry.public_data_detail_pk
            or not isinstance(file_id, str)
            or not file_id.startswith("FILE_")
            or str(metadata.get("fileDetailSn")) != "1"
            or not info.get("dataNm")
        ):
            raise ResponseParseError(f"{dataset}: invalid portal download metadata")

        with TemporaryFile() as content:
            await download_into(
                self._public_transport,
                "https://www.data.go.kr/cmm/cmm/fileDownload.do",
                params={"atchFileId": file_id, "fileDetailSn": "1", "dataNm": info["dataNm"]},
                sink=content,
                limit=_CSV_LIMITS[dataset],
            )
            stop = Event()
            worker = asyncio.create_task(asyncio.to_thread(_validate_csv, content, entry, stop))
            try:
                encoding = await asyncio.shield(worker)
            except asyncio.CancelledError:
                stop.set()
                await asyncio.gather(worker, return_exceptions=True)
                raise
            content.seek(0)
            with io.TextIOWrapper(content, encoding=encoding, newline="") as source:
                reader = csv.reader(source, strict=True)
                headers = [key.strip() for key in next(reader)]
                for count, row in enumerate(reader, 1):
                    yield PublicFileDataRecord(raw=dict(zip(headers, row, strict=True)))
                    if count % _BATCH == 0:
                        await asyncio.sleep(0)

    def datasets(self) -> tuple[FileDataCatalogEntry, ...]:
        return tuple(FILE_DATASETS.values())

    async def list(
        self,
        dataset: str | FileDataCatalogEntry,
        *,
        page_no: int = 1,
        per_page: int = 100,
        **filters: Any,
    ) -> StandardPage[PublicFileDataRecord]:
        if page_no <= 0:
            raise ValidationError("page_no must be greater than 0")
        if per_page <= 0 or per_page > DEFAULT_MAX_PAGE_SIZE:
            raise ValidationError(f"per_page must be between 1 and {DEFAULT_MAX_PAGE_SIZE}")

        entry = dataset if isinstance(dataset, FileDataCatalogEntry) else get_file_dataset(dataset)
        params = _request_params(page_no=page_no, per_page=per_page, filters=filters)
        payload = _parse_response(await self._transport.get(entry.endpoint_url, params=params))
        _raise_for_error(payload)
        raw_items = _payload_items(payload)
        items = [
            self._adapter.validate_python({**raw, "raw": dict(raw)})
            for raw in raw_items
        ]
        raw_total_count = payload.get("totalCount")
        page = StandardPage[PublicFileDataRecord](
            total_count=_int_value(raw_total_count, len(items)),
            page_no=_int_value(payload.get("page"), page_no),
            num_of_rows=_int_value(payload.get("perPage"), per_page),
            items=items,
        )
        setattr(page, "total_count_known", raw_total_count not in (None, ""))  # noqa: B010
        return page

    async def iter_pages(
        self,
        dataset: str | FileDataCatalogEntry,
        *,
        per_page: int = DEFAULT_MAX_PAGE_SIZE,
        max_pages: int | None = None,
        **filters: Any,
    ) -> AsyncIterator[StandardPage[PublicFileDataRecord]]:
        if max_pages is not None and max_pages <= 0:
            raise ValidationError("max_pages must be greater than 0")
        page_no = 1
        while True:
            page = await self.list(dataset, page_no=page_no, per_page=per_page, **filters)
            yield page
            if not page.items:
                return
            if max_pages is not None and page_no >= max_pages:
                return
            total_count_known = getattr(page, "total_count_known", True)
            if total_count_known and page.total_pages and page_no >= page.total_pages:
                return
            reached_known_end = total_count_known and page.total_count <= page_no * page.num_of_rows
            if len(page.items) < page.num_of_rows and reached_known_end:
                return
            page_no += 1

    async def iter_all(
        self,
        dataset: str | FileDataCatalogEntry,
        *,
        per_page: int = DEFAULT_MAX_PAGE_SIZE,
        max_pages: int | None = None,
        **filters: Any,
    ) -> AsyncIterator[PublicFileDataRecord]:
        async for page in self.iter_pages(
            dataset, per_page=per_page, max_pages=max_pages, **filters
        ):
            for item in page.items:
                yield item

    async def seoul_bookstores(self, **kwargs: Any) -> StandardPage[PublicFileDataRecord]:
        return await self.list("datagokr_seoul_bookstores", **kwargs)

    async def gyeonggi_muslim_friendly_restaurants(
        self, **kwargs: Any
    ) -> StandardPage[PublicFileDataRecord]:
        return await self.list("datagokr_gyeonggi_muslim_friendly_restaurants", **kwargs)

    async def ansan_world_restaurants(
        self, **kwargs: Any
    ) -> StandardPage[PublicFileDataRecord]:
        return await self.list("datagokr_ansan_world_restaurants", **kwargs)

    async def jeju_local_restaurants(
        self, **kwargs: Any
    ) -> StandardPage[PublicFileDataRecord]:
        return await self.list("datagokr_jeju_local_restaurants", **kwargs)

    async def parking_facilities(self, **kwargs: Any) -> StandardPage[PublicFileDataRecord]:
        return await self.list("datagokr_parking_facilities", **kwargs)

    async def river_museums(self, **kwargs: Any) -> StandardPage[PublicFileDataRecord]:
        return await self.list("datagokr_river_museums", **kwargs)

    async def eutteum_villages(self, **kwargs: Any) -> StandardPage[PublicFileDataRecord]:
        return await self.list("datagokr_eutteum_villages", **kwargs)

    async def rural_villages(self, **kwargs: Any) -> StandardPage[PublicFileDataRecord]:
        return await self.list("datagokr_rural_villages", **kwargs)

    async def visiting_breweries(self, **kwargs: Any) -> StandardPage[PublicFileDataRecord]:
        return await self.list("datagokr_visiting_breweries", **kwargs)


def _validate_csv(content: BinaryIO, entry: FileDataCatalogEntry, stop: Event) -> str:
    """첫 행을 넘기기 전에 고정 판의 열과 전체 행 수를 확인한다."""
    for encoding in ("utf-8-sig", "cp949"):
        try:
            content.seek(0)
            source = io.TextIOWrapper(content, encoding=encoding, newline="")
            try:
                reader = csv.reader(source, strict=True)
                headers = [key.strip() for key in next(reader, [])]
                if (
                    not set(entry.csv_columns).issubset(headers)
                    or "" in headers
                    or len(set(headers)) != len(headers)
                ):
                    raise ResponseParseError(f"{entry.slug}: invalid CSV headers")
                count = 0
                for row in reader:
                    if count % _BATCH == 0 and stop.is_set():
                        raise asyncio.CancelledError
                    if len(row) != len(headers):
                        raise ResponseParseError(f"{entry.slug}: invalid CSV row width")
                    count += 1
                if not count or count != entry.row_count:
                    raise ResponseParseError(f"{entry.slug}: unexpected CSV row count {count}")
                return encoding
            finally:
                source.detach()
        except UnicodeDecodeError:
            continue
        except csv.Error:
            raise ResponseParseError(f"{entry.slug}: malformed CSV") from None
    raise ResponseParseError(f"{entry.slug}: expected UTF-8 or CP949 CSV")


def _request_params(
    *,
    page_no: int,
    per_page: int,
    filters: Mapping[str, Any],
) -> dict[str, Any]:
    params: dict[str, Any] = {"page": page_no, "perPage": per_page}
    for key, value in filters.items():
        if value not in (None, ""):
            params[key] = value
    return params


def _parse_response(content: bytes) -> Mapping[str, Any]:
    if not content.strip():
        raise ResponseParseError("empty file data response body")
    try:
        text = content.decode("utf-8-sig")
    except UnicodeDecodeError:
        try:
            text = content.decode("cp949")
        except UnicodeDecodeError:
            raise ResponseParseError(
                "failed to decode file data response as UTF-8 or CP949"
            ) from None
    try:
        loaded = json.loads(text)
    except json.JSONDecodeError as exc:
        raise ResponseParseError(f"invalid JSON in file data response: {exc.msg}") from None
    if isinstance(loaded, Mapping):
        return loaded
    raise ApiErrorResponse(code="PARSE_ERROR", message="file data response root was not an object")


def _payload_items(payload: Mapping[str, Any]) -> list[Mapping[str, Any]]:
    rows = payload.get("data") or payload.get("items") or []
    if isinstance(rows, Mapping):
        return [rows]
    if isinstance(rows, list | tuple):
        return [row for row in rows if isinstance(row, Mapping)]
    return []


def _raise_for_error(payload: Mapping[str, Any]) -> None:
    code = _optional_str(payload.get("code") or payload.get("resultCode"))
    message = _optional_str(
        payload.get("msg") or payload.get("message") or payload.get("resultMsg")
    )
    if code in (None, "", "0", "00", "NORMAL_CODE"):
        return
    raise ApiErrorResponse(code=code or "UNKNOWN", message=message or "", payload=dict(payload))


def _int_value(value: Any, default: int = 0) -> int:
    if value in (None, ""):
        return default
    try:
        return int(str(value).replace(",", ""))
    except (TypeError, ValueError):
        return default


def _optional_str(value: Any) -> str | None:
    if value is None:
        return None
    text = str(value).strip()
    return text or None
