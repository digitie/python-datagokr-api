from __future__ import annotations

import asyncio
import gzip
import json
from collections.abc import AsyncIterator
from dataclasses import replace
from threading import Event
from typing import Any

import httpx
import pytest

from datagokr import DataGoKrClient, ResponseParseError
from datagokr.exceptions import ApiErrorResponse
from datagokr.services import FILE_DATASETS, FileDataService, file_data, get_file_dataset


class FakeTransport:
    def __init__(self, *responses: bytes) -> None:
        self.responses = list(responses)
        self.calls: list[tuple[str, dict[str, Any] | None]] = []

    async def get(self, path: str, params: dict[str, Any] | None = None) -> bytes:
        self.calls.append((path, params))
        return self.responses.pop(0)

    async def aclose(self) -> None:
        pass


def test_file_data_catalog_contains_curated_candidates() -> None:
    assert set(FILE_DATASETS) == {
        "datagokr_parking_facilities",
        "datagokr_river_museums",
        "datagokr_eutteum_villages",
        "datagokr_rural_villages",
        "datagokr_visiting_breweries",
        "datagokr_seoul_bookstores",
        "datagokr_gyeonggi_muslim_friendly_restaurants",
        "datagokr_ansan_world_restaurants",
        "datagokr_jeju_local_restaurants",
    }

    ansan = get_file_dataset("datagokr_ansan_world_restaurants")
    assert ansan.public_data_pk == "15152605"
    assert ansan.public_data_detail_pk == "uddi:565415a5-1323-4317-8bc6-b5c914cbd7ec"
    assert ansan.endpoint_url.endswith("/15152605/v1/uddi:565415a5-1323-4317-8bc6-b5c914cbd7ec")
    assert ansan.row_count == 44


async def test_file_data_service_parses_odcloud_response_and_preserves_raw() -> None:
    transport = FakeTransport(
        """
        {
          "page": 1,
          "perPage": 1,
          "totalCount": 44,
          "data": [
            {
              "가게명": "사마르칸트",
              "음식종류": "우즈베키스탄 음식",
              "주소": "경기도 안산시 단원구"
            }
          ]
        }
        """.encode()
    )
    service = FileDataService(transport=transport)

    page = await service.ansan_world_restaurants(per_page=1, **{"가게명": "사마르칸트"})

    assert page.total_count == 44
    assert page.items[0].raw["가게명"] == "사마르칸트"
    assert page.items[0].raw["음식종류"] == "우즈베키스탄 음식"
    assert transport.calls[0] == (
        "https://api.odcloud.kr/api/15152605/v1/uddi:565415a5-1323-4317-8bc6-b5c914cbd7ec",
        {"page": 1, "perPage": 1, "가게명": "사마르칸트"},
    )


async def test_file_data_service_rejects_invalid_page_size() -> None:
    service = FileDataService(transport=FakeTransport(b"{}"))

    with pytest.raises(ValueError, match="per_page"):
        await service.seoul_bookstores(per_page=0)


async def test_file_data_service_raises_api_error_response() -> None:
    service = FileDataService(
        transport=FakeTransport(b'{"code": "-401", "msg": "SERVICE_KEY_IS_NOT_REGISTERED"}')
    )

    with pytest.raises(ApiErrorResponse, match="-401"):
        await service.jeju_local_restaurants()


@pytest.mark.parametrize("encoding", ["utf-8-sig", "cp949"])
async def test_csv_keeps_values_and_uses_keyless_transport(encoding: str) -> None:
    entry = FILE_DATASETS["datagokr_river_museums"]
    content = (
        " 문화관명 ,구간명,주소,전화번호,운영시간,주요시설,추가\r\n"
        + '문화관,강,"주소, 상세",,09:00,"첫째\n둘째", 01 \r\n' * 5
    )

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "www.data.go.kr"
        assert "serviceKey" not in request.url.params
        if request.url.path == "/tcs/dss/selectFileDataDownload.do":
            assert request.url.params["publicDataDetailPk"] == entry.public_data_detail_pk
            assert request.url.params["publicDataPk"] == "15006197"
            return httpx.Response(200, json=_metadata())
        assert request.url.path == "/cmm/cmm/fileDownload.do"
        assert dict(request.url.params) == {
            "atchFileId": "FILE_1",
            "fileDetailSn": "1",
            "dataNm": "강문화관",
        }
        return httpx.Response(200, content=content.encode(encoding))

    async with DataGoKrClient(
        api_key="test", http_transport=httpx.MockTransport(respond)
    ) as client:
        rows = [row.raw async for row in client.file_data.iter_file_all(entry.slug)]
    assert len(rows) == 5
    assert rows[0]["문화관명"] == "문화관"
    assert rows[0]["추가"] == " 01 "
    assert rows[0]["전화번호"] == ""
    assert rows[0]["주요시설"] == "첫째\n둘째"


def _metadata() -> dict[str, Any]:
    return {
        "status": True,
        "atchFileId": "FILE_1",
        "fileDetailSn": "1",
        "dataSetFileDetailInfo": {
            "publicDataPk": "15006197",
            "publicDataDetailPk": FILE_DATASETS["datagokr_river_museums"].public_data_detail_pk,
            "dataNm": "강문화관",
        },
    }


@pytest.mark.parametrize(
    "body",
    [
        "문화관명,구간명,주소,전화번호,운영시간,주요시설\n1,2,3,4,5,6\n",
        "문화관명,구간명,주소,전화번호,운영시간,주요시설\n" + "1,2,3,4,5,6\n" * 4 + "1,2\n",
        "문화관명,구간명,주소,전화번호,운영시간,주요시설, 주소 \n" + "1,2,3,4,5,6,7\n" * 5,
        '문화관명,구간명,주소,전화번호,운영시간,주요시설\n1,2,3,4,5,"',
        "<html>error</html>",
    ],
)
async def test_bad_csv_rejected_before_first_row(body: str) -> None:
    public = FakeTransport(json.dumps(_metadata()).encode(), body.encode())
    service = FileDataService(transport=FakeTransport(), public_transport=public)
    with pytest.raises(ResponseParseError):
        await anext(service.iter_file_all("datagokr_river_museums"))


async def test_wrong_file_version_stops_before_download() -> None:
    metadata = _metadata()
    metadata["dataSetFileDetailInfo"]["publicDataDetailPk"] = "wrong"
    public = FakeTransport(json.dumps(metadata).encode())
    service = FileDataService(transport=FakeTransport(), public_transport=public)
    with pytest.raises(ResponseParseError):
        await anext(service.iter_file_all("datagokr_river_museums"))
    with pytest.raises(ValueError):
        await anext(service.iter_file_all("datagokr_seoul_bookstores"))


@pytest.mark.parametrize(
    ("name", "dataset_id", "column"),
    [
        ("parking_facilities", "15134478", "주차장 관리번호"),
        ("river_museums", "15006197", "문화관명"),
        ("eutteum_villages", "15117119", "마을명"),
        ("rural_villages", "15132811", "체험마을명"),
        ("visiting_breweries", "15048756", "상호명"),
    ],
)
async def test_odcloud_catalog_calls(name: str, dataset_id: str, column: str) -> None:
    entry = get_file_dataset(f"datagokr_{name}")
    row = {column: "표본", "주소": ""}

    def respond(request: httpx.Request) -> httpx.Response:
        assert request.url.host == "api.odcloud.kr"
        assert request.url.path == f"/api/{dataset_id}/v1/{entry.public_data_detail_pk}"
        assert dict(request.url.params) == {"page": "2", "perPage": "1", "serviceKey": "test"}
        return httpx.Response(
            200,
            json={
                "page": 2,
                "perPage": 1,
                "totalCount": 5,
                "matchCount": 5,
                "currentCount": 1,
                "data": [row],
            },
        )

    async with DataGoKrClient(
        api_key="test", http_transport=httpx.MockTransport(respond)
    ) as client:
        page = await getattr(client.file_data, name)(page_no=2, per_page=1)
    assert page.total_pages == 5
    assert page.items[0].raw == row


@pytest.mark.parametrize("metadata", [True, False])
async def test_limit_without_length(metadata: bool) -> None:
    class Stream(httpx.AsyncByteStream):
        closed = False

        async def __aiter__(self) -> AsyncIterator[bytes]:
            yield gzip.compress(b"x" * (1024 * 1024 + 1))
            pytest.fail("read beyond limit")

        async def aclose(self) -> None:
            self.closed = True

    stream = Stream()

    def respond(request: httpx.Request) -> httpx.Response:
        if not metadata and "selectFileDataDownload" in request.url.path:
            return httpx.Response(200, json=_metadata())
        return httpx.Response(200, headers={"Content-Encoding": "gzip"}, stream=stream)

    async with DataGoKrClient(http_transport=httpx.MockTransport(respond)) as client:
        with pytest.raises(ResponseParseError, match="byte limit"):
            await anext(client.file_data.iter_file_all("datagokr_river_museums"))
    assert stream.closed


@pytest.fixture
def generated(monkeypatch: pytest.MonkeyPatch) -> FileDataService:
    slug = "datagokr_river_museums"
    monkeypatch.setitem(FILE_DATASETS, slug, replace(FILE_DATASETS[slug], row_count=4096))
    body = "문화관명,구간명,주소,전화번호,운영시간,주요시설\n" + "1,2,3,4,5,6\n" * 4096
    public = FakeTransport(json.dumps(_metadata()).encode(), body.encode())
    return FileDataService(transport=FakeTransport(), public_transport=public)


async def test_validation_cancel(
    generated: FileDataService, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = asyncio.Event()
    loop = asyncio.get_running_loop()
    stopped = Event()

    class Signal(Event):
        def is_set(self) -> bool:
            loop.call_soon_threadsafe(started.set)
            if self.wait(2):
                stopped.set()
                return True
            return False

    monkeypatch.setattr(file_data, "Event", Signal)

    async def first() -> None:
        await anext(generated.iter_file_all("datagokr_river_museums"))

    task = asyncio.create_task(first())
    await asyncio.wait_for(started.wait(), 2)
    task.cancel()
    with pytest.raises(asyncio.CancelledError):
        await task
    assert stopped.is_set()


@pytest.mark.parametrize("cancel", [True, False])
async def test_consumption_checkpoint(generated: FileDataService, cancel: bool) -> None:
    heartbeat = asyncio.Event()
    count = 0

    async def consume() -> None:
        nonlocal count
        async for _ in generated.iter_file_all("datagokr_river_museums"):
            count += 1
            if count == 1:
                loop = asyncio.get_running_loop()
                loop.call_soon(heartbeat.set)
                if cancel:
                    loop.call_soon(task.cancel)
            if count == 129:
                assert heartbeat.is_set()

    task = asyncio.create_task(consume())
    if cancel:
        with pytest.raises(asyncio.CancelledError):
            await task
        assert 0 < count < 4096
    else:
        await task
        assert count == 4096


async def test_early_close(generated: FileDataService, monkeypatch: pytest.MonkeyPatch) -> None:
    temp = file_data.TemporaryFile()
    monkeypatch.setattr(file_data, "TemporaryFile", lambda: temp)
    rows = generated.iter_file_all("datagokr_river_museums")
    await anext(rows)
    assert not temp.closed
    await rows.aclose()
    assert temp.closed
