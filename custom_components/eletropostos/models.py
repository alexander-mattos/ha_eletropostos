"""Data models and Open Charge Map parsing helpers."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
import math
import re
from typing import Any

from .const import (
    FAST_DC_MIN_KW,
    OCM_AC_CURRENT_TYPE_IDS,
    OCM_CONNECTION_CATEGORY_MAP,
    OCM_DC_CURRENT_TYPE_ID,
    OCM_FAST_LEVEL_ID,
)

_EARTH_RADIUS_KM = 6371.0

_CURRENCY_AMOUNT_RE = re.compile(
    r"(?:r\$|\$|€|£|brl|usd|eur)\s*(\d+(?:[.,]\d+)?)",
    re.IGNORECASE,
)
_RATE_AMOUNT_RE = re.compile(
    r"\b(\d+(?:[.,]\d+)?)\s*(?:/|\b(?:per|por)\s+)(?:kwh|min|h|hr|hora|hour)\b"
    r"|\b(\d+(?:[.,]\d+)?)\s*(?:reais|centavos)\b",
    re.IGNORECASE,
)
_FREE_WORD_RE = re.compile(
    r"\b(?:free|gr[aá]tis|gratuit[oa])\b",
    re.IGNORECASE,
)
_NEGATED_FREE_RE = re.compile(
    r"\b(?:not|no|n[aã]o(?:\s+[eé])?|sem)\s+(?:free|gr[aá]tis|gratuit[oa]|gratuidade)\b",
    re.IGNORECASE,
)
_PAID_WORD_RE = re.compile(
    r"\b(?:paid|pag[oa]s?|cobrad[oa]s?|cobran[cç]a|tarifa|fee)\b",
    re.IGNORECASE,
)
_ZERO_PRICE_RE = re.compile(
    r"(?:r\$|\$|€|£)?\s*0(?:[.,]0+)?(?:\s*(?:/|\b(?:per|por)\s+)(?:kwh|min|h))?\b",
    re.IGNORECASE,
)
_CONDITIONAL_PAID_RE = re.compile(
    r"\b(?:then|after|depois|ap[oó]s|recarga)\b",
    re.IGNORECASE,
)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Compute great-circle distance in kilometers between two WGS84 points."""
    if lat1 == lat2 and lon1 == lon2:
        return 0.0
    phi1 = math.radians(lat1)
    phi2 = math.radians(lat2)
    d_phi = math.radians(lat2 - lat1)
    d_lambda = math.radians(lon2 - lon1)
    a = (
        math.sin(d_phi / 2.0) ** 2
        + math.cos(phi1) * math.cos(phi2) * math.sin(d_lambda / 2.0) ** 2
    )
    c = 2.0 * math.atan2(math.sqrt(a), math.sqrt(max(0.0, 1.0 - a)))
    return _EARTH_RADIUS_KM * c


def classify_connector(connection_type_id: int | None, raw_title: str | None) -> str:
    """Map an Open Charge Map connection type to a normalized filter category."""
    if isinstance(connection_type_id, int) and connection_type_id in OCM_CONNECTION_CATEGORY_MAP:
        return OCM_CONNECTION_CATEGORY_MAP[connection_type_id]
    if raw_title:
        lowered = raw_title.lower()
        if "gb/t" in lowered or "gb-t" in lowered:
            return "gbt"
        if "ccs" in lowered and "type 2" in lowered:
            return "ccs2"
        if "ccs" in lowered and "type 1" in lowered:
            return "type1"
        if "chademo" in lowered:
            return "chademo"
        if "type 2" in lowered:
            return "type2"
        if "type 1" in lowered or "j1772" in lowered:
            return "type1"
    return "other"


def _has_positive_price(text: str) -> bool:
    for match in _CURRENCY_AMOUNT_RE.finditer(text):
        num = float(match.group(1).replace(",", "."))
        if num > 0:
            return True
    for match in _RATE_AMOUNT_RE.finditer(text):
        raw = match.group(1) or match.group(2)
        if raw and float(raw.replace(",", ".")) > 0:
            return True
    return False


def detect_is_free(usage_cost: str | None, usage_type: dict[str, Any] | None) -> bool:
    """Conservatively determine whether a charging station is free to use."""
    text = (usage_cost or "").strip()
    if text:
        if _NEGATED_FREE_RE.search(text):
            return False
        if _PAID_WORD_RE.search(text):
            return False
        if _has_positive_price(text):
            return False
        if _CONDITIONAL_PAID_RE.search(text) and re.search(r"[1-9]", text):
            return False
        if _FREE_WORD_RE.search(text):
            return True
        if _ZERO_PRICE_RE.fullmatch(text):
            return True
        return False

    if isinstance(usage_type, dict):
        title = str(usage_type.get("Title") or "")
        is_pay_at_location = usage_type.get("IsPayAtLocation")
        if (
            is_pay_at_location is False
            and not _NEGATED_FREE_RE.search(title)
            and not _PAID_WORD_RE.search(title)
            and _FREE_WORD_RE.search(title)
        ):
            return True
    return False


def _to_float(value: Any) -> float | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        result = float(value)
    except (TypeError, ValueError):
        return None
    if math.isnan(result) or math.isinf(result):
        return None
    return result


def _to_int(value: Any) -> int | None:
    if value is None or isinstance(value, bool):
        return None
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _resolve_current_type(current_type_id: int | None) -> str | None:
    if current_type_id == OCM_DC_CURRENT_TYPE_ID:
        return "DC"
    if current_type_id in OCM_AC_CURRENT_TYPE_IDS:
        return "AC"
    return None


@dataclass(frozen=True, slots=True)
class Connector:
    """Normalized connector group for a charging station."""

    category: str
    raw_title: str
    power_kw: float | None
    current_type: str | None
    quantity: int
    is_operational: bool | None

    def to_dict(self) -> dict[str, Any]:
        return {
            "category": self.category,
            "raw_title": self.raw_title,
            "power_kw": self.power_kw,
            "current_type": self.current_type,
            "quantity": self.quantity,
            "is_operational": self.is_operational,
        }


@dataclass(frozen=True, slots=True)
class ChargingStation:
    """Normalized Open Charge Map charging station."""

    id: int
    title: str
    operator: str | None
    address: str
    access_comments: str | None
    latitude: float
    longitude: float
    distance_km: float
    is_operational: bool | None
    status_code: str
    status_title: str | None
    usage_cost: str | None
    is_free: bool
    is_membership_required: bool
    max_power_kw: float | None
    is_fast_dc: bool
    total_points: int
    connectors: list[Connector] = field(default_factory=list)
    connector_categories: list[str] = field(default_factory=list)
    last_status_update: str | None = None
    google_maps_url: str = ""
    waze_url: str = ""

    @property
    def connectors_summary(self) -> str:
        """Compact summary string for sensor/geo_location attributes."""
        if not self.connectors:
            return ""
        parts: list[str] = []
        for conn in self.connectors:
            label = conn.category.upper() if conn.category != "other" else conn.raw_title
            if conn.power_kw is not None:
                kw_str = (
                    f"{int(conn.power_kw)}"
                    if conn.power_kw.is_integer()
                    else f"{conn.power_kw:.1f}"
                )
                parts.append(f"{conn.quantity}x {label} ({kw_str} kW)")
            else:
                parts.append(f"{conn.quantity}x {label}")
        return ", ".join(parts)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "title": self.title,
            "operator": self.operator,
            "address": self.address,
            "access_comments": self.access_comments,
            "latitude": self.latitude,
            "longitude": self.longitude,
            "distance_km": round(self.distance_km, 2),
            "is_operational": self.is_operational,
            "status_code": self.status_code,
            "status_title": self.status_title,
            "usage_cost": self.usage_cost,
            "is_free": self.is_free,
            "is_membership_required": self.is_membership_required,
            "max_power_kw": self.max_power_kw,
            "is_fast_dc": self.is_fast_dc,
            "total_points": self.total_points,
            "connector_categories": list(self.connector_categories),
            "connectors": [conn.to_dict() for conn in self.connectors],
            "last_status_update": self.last_status_update,
            "google_maps_url": self.google_maps_url,
            "waze_url": self.waze_url,
        }

    def to_summary_dict(self) -> dict[str, Any]:
        """Lean representation for top_3 sensor attribute (keeps Recorder small)."""
        return {
            "id": self.id,
            "title": self.title,
            "operator": self.operator,
            "distance_km": round(self.distance_km, 1),
            "max_power_kw": self.max_power_kw,
            "is_fast_dc": self.is_fast_dc,
            "status_code": self.status_code,
            "google_maps_url": self.google_maps_url,
            "waze_url": self.waze_url,
        }


@dataclass(frozen=True, slots=True)
class CoordinatorData:
    """Snapshot produced by EletropostosCoordinator."""

    stations: list[ChargingStation]
    reference_lat: float
    reference_lon: float
    source_label: str
    source_entity: str | None
    location_mode: str
    using_fallback: bool
    radius_km: float
    last_updated: str
    is_stale: bool = False
    last_error: str | None = None

    def with_stale_error(self, error: str) -> CoordinatorData:
        """Return a copy marking data as stale while retaining cached stations."""
        return replace(self, is_stale=True, last_error=error)


def _format_address(address_info: dict[str, Any]) -> str:
    line1 = str(address_info.get("AddressLine1") or "").strip()
    town = str(address_info.get("Town") or "").strip()
    state = str(address_info.get("StateOrProvince") or "").strip()
    city_state = ", ".join(part for part in (town, state) if part)
    if line1 and city_state:
        return f"{line1} - {city_state}"
    return line1 or city_state


def parse_ocm_station(
    raw: dict[str, Any], ref_lat: float, ref_lon: float
) -> ChargingStation | None:
    """Parse a single Open Charge Map POI object defensively."""
    if not isinstance(raw, dict):
        return None
    address_info = raw.get("AddressInfo")
    if not isinstance(address_info, dict):
        return None

    lat = _to_float(address_info.get("Latitude"))
    lon = _to_float(address_info.get("Longitude"))
    if lat is None or lon is None or not (-90.0 <= lat <= 90.0 and -180.0 <= lon <= 180.0):
        return None

    station_id = _to_int(raw.get("ID"))
    if station_id is None:
        return None

    raw_title = address_info.get("Title")
    title = str(raw_title).strip() if raw_title else f"OCM #{station_id}"
    if not title:
        title = f"OCM #{station_id}"

    operator_info = raw.get("OperatorInfo")
    operator: str | None = None
    if isinstance(operator_info, dict) and operator_info.get("Title"):
        operator = str(operator_info["Title"]).strip() or None

    status_info = raw.get("StatusType")
    is_operational: bool | None = None
    status_title: str | None = None
    if isinstance(status_info, dict):
        raw_op = status_info.get("IsOperational")
        if isinstance(raw_op, bool):
            is_operational = raw_op
        if status_info.get("Title"):
            status_title = str(status_info["Title"]).strip() or None

    if is_operational is True:
        status_code = "operational"
    elif is_operational is False:
        status_code = "non_operational"
    else:
        status_code = "unknown"

    usage_type = raw.get("UsageType")
    is_membership_required = bool(
        isinstance(usage_type, dict) and usage_type.get("IsMembershipRequired") is True
    )
    usage_cost_raw = raw.get("UsageCost")
    usage_cost = str(usage_cost_raw).strip() if usage_cost_raw else None
    if usage_cost == "":
        usage_cost = None
    is_free = detect_is_free(usage_cost, usage_type if isinstance(usage_type, dict) else None)

    raw_connections = raw.get("Connections")
    grouped: dict[tuple[str, float | None, str | None], dict[str, Any]] = {}
    is_fast_dc = False
    max_power_kw: float | None = None
    categories_order: list[str] = []

    if isinstance(raw_connections, list):
        for conn in raw_connections:
            if not isinstance(conn, dict):
                continue
            conn_type_id = _to_int(conn.get("ConnectionTypeID"))
            conn_type_obj = conn.get("ConnectionType")
            conn_raw_title = (
                str(conn_type_obj.get("Title")).strip()
                if isinstance(conn_type_obj, dict) and conn_type_obj.get("Title")
                else ""
            )
            category = classify_connector(conn_type_id, conn_raw_title)
            if category not in categories_order:
                categories_order.append(category)

            power_kw = _to_float(conn.get("PowerKW"))
            if power_kw is not None and power_kw <= 0:
                power_kw = None

            level_id = _to_int(conn.get("LevelID"))
            current_type_id = _to_int(conn.get("CurrentTypeID"))
            current_type = _resolve_current_type(current_type_id)

            if (
                (power_kw is not None and power_kw >= FAST_DC_MIN_KW)
                or level_id == OCM_FAST_LEVEL_ID
                or current_type_id == OCM_DC_CURRENT_TYPE_ID
            ):
                is_fast_dc = True

            if power_kw is not None and (max_power_kw is None or power_kw > max_power_kw):
                max_power_kw = power_kw

            qty = _to_int(conn.get("Quantity"))
            quantity = qty if qty is not None and qty > 0 else 1

            conn_status = conn.get("StatusType")
            conn_op: bool | None = (
                conn_status.get("IsOperational")
                if isinstance(conn_status, dict)
                and isinstance(conn_status.get("IsOperational"), bool)
                else None
            )

            group_key = (category, power_kw, current_type)
            if group_key not in grouped:
                grouped[group_key] = {
                    "category": category,
                    "raw_title": conn_raw_title or category.upper(),
                    "power_kw": power_kw,
                    "current_type": current_type,
                    "quantity": quantity,
                    "is_operational": conn_op,
                }
            else:
                grouped[group_key]["quantity"] += quantity
                if grouped[group_key]["is_operational"] is not True and conn_op is True:
                    grouped[group_key]["is_operational"] = True

    connectors = [Connector(**item) for item in grouped.values()]
    connector_sum = sum(conn.quantity for conn in connectors)
    num_points = _to_int(raw.get("NumberOfPoints"))
    total_points = connector_sum if connector_sum > 0 else max(0, num_points or 0)

    distance_km = haversine_km(ref_lat, ref_lon, lat, lon)
    access_comments_raw = address_info.get("AccessComments")
    access_comments = str(access_comments_raw).strip() if access_comments_raw else None
    if access_comments == "":
        access_comments = None

    last_status_raw = raw.get("DateLastStatusUpdate")
    last_status_update = str(last_status_raw).strip() if last_status_raw else None

    return ChargingStation(
        id=station_id,
        title=title,
        operator=operator,
        address=_format_address(address_info),
        access_comments=access_comments,
        latitude=lat,
        longitude=lon,
        distance_km=distance_km,
        is_operational=is_operational,
        status_code=status_code,
        status_title=status_title,
        usage_cost=usage_cost,
        is_free=is_free,
        is_membership_required=is_membership_required,
        max_power_kw=max_power_kw,
        is_fast_dc=is_fast_dc,
        total_points=total_points,
        connectors=connectors,
        connector_categories=categories_order,
        last_status_update=last_status_update,
        google_maps_url=f"https://www.google.com/maps/dir/?api=1&destination={lat},{lon}",
        waze_url=f"https://waze.com/ul?ll={lat},{lon}&navigate=yes",
    )


def parse_ocm_stations(
    raw_items: list[dict[str, Any]], ref_lat: float, ref_lon: float
) -> list[ChargingStation]:
    """Parse and sort Open Charge Map stations by ascending distance."""
    stations: list[ChargingStation] = []
    for item in raw_items:
        parsed = parse_ocm_station(item, ref_lat, ref_lon)
        if parsed is not None:
            stations.append(parsed)
    stations.sort(key=lambda s: (s.distance_km, s.id))
    return stations
