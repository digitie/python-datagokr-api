from __future__ import annotations

import os

import pytest

from datagokr import DataGoKrClient


@pytest.mark.live
@pytest.mark.parametrize("method", ["facilities", "operations", "realtime"])
async def test_live_parking_info(method: str) -> None:
    if not os.getenv("DATA_GO_KR_SERVICE_KEY"):
        pytest.skip("DATA_GO_KR_SERVICE_KEY is required")
    async with DataGoKrClient(max_rps=1) as client:
        page = await getattr(client.parking_info, method)(num_of_rows=3)
    assert page.items
    assert all(item.prk_center_id == item.raw["prk_center_id"] for item in page.items)
