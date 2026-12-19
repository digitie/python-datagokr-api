from __future__ import annotations

import os

import pytest

from datagokr import DataGoKrClient
from datagokr.exceptions import TransportError

pytestmark = pytest.mark.live


def _api_key() -> str | None:
    return os.getenv("DATA_GO_KR_SERVICE_KEY")


def _skip_if_unapproved(exc: TransportError) -> None:
    if exc.status_code == 403 or "403" in str(exc) or "Forbidden" in str(exc):
        pytest.skip("DATA_GO_KR_SERVICE_KEY is not approved for this standard endpoint")
    raise exc


@pytest.mark.parametrize(
    ("service_name", "name_attr"),
    [
        ("museum_art", "fclty_nm"),
        ("parking", "prkplce_nm"),
        ("tourist_attraction", "trrsrt_nm"),
        ("festival", "fstvl_nm"),
        ("special_street", "stret_nm"),
        ("traditional_market", "mrkt_nm"),
        ("city_park", "park_nm"),
        ("rural_experience_village", "exprn_vilage_nm"),
        ("recreation_forest", "rcrfrst_nm"),
    ],
)
async def test_live_standard_endpoint_returns_items(service_name: str, name_attr: str) -> None:
    api_key = _api_key()
    if not api_key:
        pytest.skip("data.go.kr service key is required")

    async with DataGoKrClient(api_key=api_key) as client:
        service = getattr(client, service_name)
        try:
            page = await service.list(num_of_rows=3)
        except TransportError as exc:
            _skip_if_unapproved(exc)

    assert page.total_count >= len(page.items)
    assert page.items
    assert getattr(page.items[0], name_attr)
