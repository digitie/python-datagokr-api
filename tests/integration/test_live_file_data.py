from __future__ import annotations

import os

import pytest

from datagokr import FILE_DATASETS, DataGoKrClient
from datagokr.exceptions import TransportError


@pytest.mark.live
@pytest.mark.parametrize("slug", sorted(FILE_DATASETS))
async def test_live_odcloud_file_data_returns_rows(slug: str) -> None:
    key = os.getenv("DATA_GO_KR_SERVICE_KEY")
    if not key:
        pytest.skip("DATA_GO_KR_SERVICE_KEY is required")
    async with DataGoKrClient(api_key=key) as client:
        try:
            page = await client.file_data.list(slug, per_page=2)
        except TransportError as exc:
            if exc.status_code in (401, 403) or "403" in str(exc) or "Forbidden" in str(exc):
                pytest.skip("DATA_GO_KR_SERVICE_KEY is not approved for this odcloud dataset")
            if exc.status_code == 404:
                pytest.skip(f"odcloud dataset {slug} returned HTTP 404 (rotated or discontinued)")
            raise
    assert page.items
    assert page.items[0].raw
    assert page.total_count >= len(page.items)


@pytest.mark.live
@pytest.mark.parametrize(
    "slug", [entry.slug for entry in FILE_DATASETS.values() if entry.csv_columns]
)
async def test_live_public_csv(slug: str) -> None:
    entry = FILE_DATASETS[slug]
    count = 0
    async with DataGoKrClient(timeout=60, max_rps=1) as client:
        async for item in client.file_data.iter_file_all(slug):
            if count == 0:
                assert set(entry.csv_columns).issubset(item.raw)
            count += 1
    assert count == entry.row_count
