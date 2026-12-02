"""포털 공개 파일 전량을 실제로 받아 모델 검증까지 통과하는지 본다(서비스키 불필요).

``-m live``로만 돈다. 파일 하나가 수천~2만 행이라 몇십 초 걸린다.
"""

from __future__ import annotations

import pytest

from datagokr import DataGoKrClient

pytestmark = pytest.mark.live


@pytest.mark.parametrize(
    ("service_name", "name_attr"),
    [
        ("tourist_attraction", "trrsrt_nm"),
        ("city_park", "park_nm"),
        ("rural_experience_village", "exprn_vilage_nm"),
        ("recreation_forest", "rcrfrst_nm"),
    ],
)
async def test_live_standard_file_parses_every_row(service_name: str, name_attr: str) -> None:
    async with DataGoKrClient() as client:
        items = [i async for i in getattr(client, service_name).iter_file_all()]
    assert items
    assert all(getattr(i, name_attr) for i in items)
    with_coord = sum(1 for i in items if i.latitude is not None and i.longitude is not None)
    assert with_coord / len(items) > 0.9
