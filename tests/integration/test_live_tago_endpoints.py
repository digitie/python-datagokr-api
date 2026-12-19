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
        pytest.skip("DATA_GO_KR_SERVICE_KEY is not approved for this TAGO endpoint")
    raise exc


async def test_live_express_bus_reference_and_terminals() -> None:
    api_key = _api_key()
    if not api_key:
        pytest.skip("DATA_GO_KR_SERVICE_KEY is required")

    async with DataGoKrClient(api_key=api_key) as client:
        try:
            cities = await client.express_bus.city_list()
            classes = await client.express_bus.class_list()
            terminals = await client.express_bus.terminal_list(num_of_rows=2)
        except TransportError as exc:
            _skip_if_unapproved(exc)

    assert cities.items
    assert classes.items
    assert terminals.items
    assert terminals.items[0].terminal_id


async def test_live_intercity_bus_reference_and_terminals() -> None:
    api_key = _api_key()
    if not api_key:
        pytest.skip("DATA_GO_KR_SERVICE_KEY is required")

    async with DataGoKrClient(api_key=api_key) as client:
        try:
            cities = await client.intercity_bus.city_list()
            classes = await client.intercity_bus.class_list()
            terminals = await client.intercity_bus.terminal_list(num_of_rows=2)
        except TransportError as exc:
            _skip_if_unapproved(exc)

    assert cities.items
    assert classes.items
    assert terminals.items
    assert terminals.items[0].terminal_id


async def test_live_train_reference_and_stations() -> None:
    api_key = _api_key()
    if not api_key:
        pytest.skip("DATA_GO_KR_SERVICE_KEY is required")

    async with DataGoKrClient(api_key=api_key) as client:
        try:
            cities = await client.train.city_list()
            classes = await client.train.class_list()
            first_city_code = str(cities.items[0].city_code)
            stations = await client.train.station_list(city_code=first_city_code, num_of_rows=2)
        except TransportError as exc:
            _skip_if_unapproved(exc)

    assert cities.items
    assert classes.items
    assert stations.items
    assert stations.items[0].station_id
