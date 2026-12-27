"""Async client for the Open Charge Map API v3."""

from __future__ import annotations

import asyncio
from typing import Any

import aiohttp

from .const import (
    FALLBACK_VALIDATION_LAT,
    FALLBACK_VALIDATION_LON,
    OCM_API_URL,
    OCM_USER_AGENT,
)
from .models import ChargingStation, parse_ocm_stations


class OpenChargeMapError(Exception):
    """Base exception for Open Charge Map client errors."""


class OpenChargeMapAuthError(OpenChargeMapError):
    """Raised when the API key is invalid or unauthorized (401/403)."""


class OpenChargeMapRateLimitError(OpenChargeMapError):
    """Raised when the Open Charge Map API rate limit is exceeded (429)."""

    def __init__(self, message: str, retry_after: int | None = None) -> None:
        super().__init__(message)
        self.retry_after = retry_after


class OpenChargeMapConnectionError(OpenChargeMapError):
    """Raised on network, timeout, server (5xx), or malformed payload errors."""


class OpenChargeMapClient:
    """Async HTTP client for Open Charge Map /v3/poi."""

    def __init__(
        self,
        session: aiohttp.ClientSession,
        api_key: str,
        timeout: float = 20.0,
    ) -> None:
        self._session = session
        self._api_key = api_key.strip()
        self._timeout = timeout

    async def async_get_nearby_stations(
        self,
        latitude: float,
        longitude: float,
        radius_km: float,
        max_results: int,
    ) -> list[ChargingStation]:
        """Fetch and normalize EV charging stations near the given coordinates."""
        params = {
            "output": "json",
            "compact": "false",
            "verbose": "false",
            "latitude": str(latitude),
            "longitude": str(longitude),
            "distance": str(radius_km),
            "distanceunit": "KM",
            "maxresults": str(max_results),
        }
        headers = {
            "X-API-Key": self._api_key,
            "User-Agent": OCM_USER_AGENT,
            "Accept": "application/json",
        }
        timeout = aiohttp.ClientTimeout(total=self._timeout)

        try:
            async with self._session.get(
                OCM_API_URL,
                params=params,
                headers=headers,
                timeout=timeout,
            ) as response:
                if response.status in (401, 403):
                    raise OpenChargeMapAuthError(
                        f"Open Charge Map authentication failed (HTTP {response.status})"
                    )
                if response.status == 429:
                    retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                    raise OpenChargeMapRateLimitError(
                        "Open Charge Map rate limit exceeded (HTTP 429)",
                        retry_after=retry_after,
                    )
                if response.status >= 400:
                    raise OpenChargeMapConnectionError(
                        f"Open Charge Map returned HTTP {response.status}"
                    )
                try:
                    payload: Any = await response.json(content_type=None)
                except (ValueError, aiohttp.ContentTypeError) as err:
                    raise OpenChargeMapConnectionError(
                        f"Invalid JSON response from Open Charge Map: {err}"
                    ) from err
        except (OpenChargeMapAuthError, OpenChargeMapRateLimitError, OpenChargeMapConnectionError):
            raise
        except asyncio.TimeoutError as err:
            raise OpenChargeMapConnectionError("Timed out connecting to Open Charge Map") from err
        except aiohttp.ClientError as err:
            raise OpenChargeMapConnectionError(
                f"Error communicating with Open Charge Map: {err}"
            ) from err

        if not isinstance(payload, list):
            raise OpenChargeMapConnectionError(
                f"Expected list response from Open Charge Map, got {type(payload).__name__}"
            )

        return parse_ocm_stations(payload, ref_lat=latitude, ref_lon=longitude)

    async def async_validate_api_key(
        self,
        latitude: float = FALLBACK_VALIDATION_LAT,
        longitude: float = FALLBACK_VALIDATION_LON,
    ) -> None:
        """Validate the configured API key with a lightweight 1-result query."""
        await self.async_get_nearby_stations(
            latitude=latitude,
            longitude=longitude,
            radius_km=5,
            max_results=1,
        )


def _parse_retry_after(header_val: str | None) -> int | None:
    if not header_val:
        return None
    try:
        parsed = int(header_val.strip())
    except ValueError:
        return None
    return parsed if parsed >= 0 else None
