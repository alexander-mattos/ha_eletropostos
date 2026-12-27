"""Tests for the Open Charge Map API v3 async client."""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp
import pytest

from custom_components.eletropostos.api import (
    OpenChargeMapAuthError,
    OpenChargeMapClient,
    OpenChargeMapConnectionError,
    OpenChargeMapRateLimitError,
)
from custom_components.eletropostos.const import OCM_API_URL


class FakeResponse:
    def __init__(
        self,
        status: int = 200,
        payload: Any = None,
        headers: dict[str, str] | None = None,
        json_error: Exception | None = None,
    ) -> None:
        self.status = status
        self._payload = payload
        self.headers = headers or {}
        self._json_error = json_error

    async def __aenter__(self) -> FakeResponse:
        return self

    async def __aexit__(self, *args: Any) -> None:
        return None

    async def json(self, content_type: Any = None) -> Any:
        if self._json_error is not None:
            raise self._json_error
        return self._payload


class FakeSession:
    def __init__(self, response: FakeResponse | None = None, error: Exception | None = None) -> None:
        self.response = response
        self.error = error
        self.calls: list[dict[str, Any]] = []

    def get(self, url: str, **kwargs: Any) -> FakeResponse:
        self.calls.append({"url": url, **kwargs})
        if self.error is not None:
            raise self.error
        assert self.response is not None
        return self.response


async def test_get_nearby_stations_sends_expected_params_and_header() -> None:
    payload = [
        {"ID": 2, "AddressInfo": {"Title": "Far", "Latitude": -23.60, "Longitude": -46.70}},
        {"ID": 1, "AddressInfo": {"Title": "Near", "Latitude": -23.551, "Longitude": -46.634}},
    ]
    session = FakeSession(FakeResponse(status=200, payload=payload))
    client = OpenChargeMapClient(session, api_key="secret-key-123")  # type: ignore[arg-type]

    stations = await client.async_get_nearby_stations(
        latitude=-23.5505, longitude=-46.6333, radius_km=15, max_results=25
    )

    assert len(session.calls) == 1
    call = session.calls[0]
    assert call["url"] == OCM_API_URL
    assert call["headers"]["X-API-Key"] == "secret-key-123"
    assert call["params"]["output"] == "json"
    assert call["params"]["compact"] == "false"
    assert call["params"]["verbose"] == "false"
    assert call["params"]["distanceunit"] == "KM"
    assert call["params"]["latitude"] == "-23.5505"
    assert call["params"]["longitude"] == "-46.6333"
    assert call["params"]["distance"] == "15"
    assert call["params"]["maxresults"] == "25"
    assert [s.id for s in stations] == [1, 2]


@pytest.mark.parametrize("status", [401, 403])
async def test_auth_error_401_and_403(status: int) -> None:
    session = FakeSession(FakeResponse(status=status, payload={"error": "denied"}))
    client = OpenChargeMapClient(session, api_key="bad-key")  # type: ignore[arg-type]

    with pytest.raises(OpenChargeMapAuthError):
        await client.async_get_nearby_stations(-23.55, -46.63, 15, 25)


async def test_rate_limit_429_parses_retry_after() -> None:
    session = FakeSession(FakeResponse(status=429, headers={"Retry-After": "45"}))
    client = OpenChargeMapClient(session, api_key="key")  # type: ignore[arg-type]

    with pytest.raises(OpenChargeMapRateLimitError) as exc_info:
        await client.async_get_nearby_stations(-23.55, -46.63, 15, 25)
    assert exc_info.value.retry_after == 45


@pytest.mark.parametrize(
    ("response", "error"),
    [
        (FakeResponse(status=503), None),
        (None, asyncio.TimeoutError()),
        (None, aiohttp.ClientError("network down")),
    ],
)
async def test_server_error_500_and_timeout(
    response: FakeResponse | None, error: Exception | None
) -> None:
    session = FakeSession(response=response, error=error)
    client = OpenChargeMapClient(session, api_key="key")  # type: ignore[arg-type]

    with pytest.raises(OpenChargeMapConnectionError):
        await client.async_get_nearby_stations(-23.55, -46.63, 15, 25)


async def test_non_list_json_raises_connection_error() -> None:
    session = FakeSession(FakeResponse(status=200, payload={"unexpected": True}))
    client = OpenChargeMapClient(session, api_key="key")  # type: ignore[arg-type]

    with pytest.raises(OpenChargeMapConnectionError):
        await client.async_get_nearby_stations(-23.55, -46.63, 15, 25)


async def test_validate_api_key_calls_maxresults_1() -> None:
    session = FakeSession(FakeResponse(status=200, payload=[]))
    client = OpenChargeMapClient(session, api_key="valid-key")  # type: ignore[arg-type]

    result = await client.async_validate_api_key(-23.55, -46.63)
    assert result is None
    assert session.calls[0]["params"]["maxresults"] == "1"
