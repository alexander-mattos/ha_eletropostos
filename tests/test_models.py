"""Tests for Open Charge Map models, connector classification, and parsing."""

from __future__ import annotations

import pytest

from custom_components.eletropostos.models import (
    classify_connector,
    detect_is_free,
    haversine_km,
    parse_ocm_station,
    parse_ocm_stations,
)


def test_haversine_km_known_distance() -> None:
    """Distance between Paulista Ave and Praca da Se in Sao Paulo."""
    dist = haversine_km(-23.5614, -46.6559, -23.5505, -46.6333)
    assert 2.5 <= dist <= 2.7
    assert haversine_km(-23.5505, -46.6333, -23.5505, -46.6333) == 0.0


@pytest.mark.parametrize(
    ("conn_id", "title", "expected"),
    [
        (33, "CCS (Type 2)", "ccs2"),
        (25, "Type 2 (Socket Only)", "type2"),
        (1036, "Type 2 (Tethered Connector)", "type2"),
        (2, "CHAdeMO", "chademo"),
        (1038, "GB-T AC - GB/T 20234.2", "gbt"),
        (1039, "GB-T AC Tethered", "gbt"),
        (1040, "GB-T DC - GB/T 20234.3", "gbt"),
        (None, "GB/T DC Fast", "gbt"),
        (1, "Type 1 (J1772)", "type1"),
        (32, "CCS (Type 1)", "type1"),
        (999, "Unknown Plug", "other"),
        (None, None, "other"),
    ],
)
def test_classify_connector_categories(
    conn_id: int | None, title: str | None, expected: str
) -> None:
    assert classify_connector(conn_id, title) == expected


@pytest.mark.parametrize(
    ("usage_cost", "usage_type", "expected"),
    [
        ("Free", None, True),
        ("Grátis", None, True),
        ("Gratuito", None, True),
        ("R$ 0,00", None, True),
        ("R$ 0", None, True),
        ("$0.00/kWh", None, True),
        (None, {"IsPayAtLocation": False, "Title": "Public - Free"}, True),
        (None, None, False),
        ("", None, False),
        ("   ", None, False),
        ("R$ 2,40/kWh", None, False),
        ("R$ 2,00/kWh", None, False),
        ("Estacionamento grátis, recarga R$ 1,80/kWh", None, False),
        ("Free 30 min then $0.40/kWh", None, False),
        ("Grátis por 1h, depois R$ 2,50/kWh", None, False),
        ("Paid", {"IsPayAtLocation": True, "Title": "Public - Pay At Location"}, False),
        ("Grátis estacionamento, R$ 0,89", None, False),
        ("Free parking, $0.35 per kWh", None, False),
        ("Free parking, R$ 0,50 per kWh", None, False),
        ("Free 30 min, €0.45", None, False),
        ("Estacionamento grátis, recarga paga", None, False),
        ("Free parking, paid charging", None, False),
        ("Not free", None, False),
        ("Não é grátis", None, False),
        ("Não gratuito", None, False),
    ],
)
def test_detect_is_free_conservative(
    usage_cost: str | None, usage_type: dict | None, expected: bool
) -> None:
    assert detect_is_free(usage_cost, usage_type) is expected


def test_parse_ocm_station_full_and_connector_grouping() -> None:
    raw = {
        "ID": 123456,
        "AddressInfo": {
            "Title": "Shopping Exemplo - G1",
            "AddressLine1": "Av. Paulista, 1000",
            "Town": "São Paulo",
            "StateOrProvince": "SP",
            "Latitude": -23.5614,
            "Longitude": -46.6559,
            "AccessComments": "Estacionamento subsolo G1",
        },
        "OperatorInfo": {"Title": "Tupinambá"},
        "StatusType": {"ID": 50, "Title": "Operational", "IsOperational": True},
        "UsageType": {"Title": "Public - Pay At Location", "IsMembershipRequired": False},
        "UsageCost": "R$ 2,40/kWh",
        "NumberOfPoints": 3,
        "DateLastStatusUpdate": "2026-12-01T10:00:00Z",
        "Connections": [
            {
                "ConnectionTypeID": 33,
                "ConnectionType": {"Title": "CCS (Type 2)"},
                "LevelID": 3,
                "CurrentTypeID": 30,
                "PowerKW": 120.0,
                "Quantity": 1,
                "StatusType": {"IsOperational": True},
            },
            {
                "ConnectionTypeID": 33,
                "ConnectionType": {"Title": "CCS (Type 2)"},
                "LevelID": 3,
                "CurrentTypeID": 30,
                "PowerKW": 120.0,
                "Quantity": 1,
                "StatusType": {"IsOperational": True},
            },
            {
                "ConnectionTypeID": 25,
                "ConnectionType": {"Title": "Type 2 (Socket Only)"},
                "LevelID": 2,
                "CurrentTypeID": 20,
                "PowerKW": 22.0,
                "Quantity": 1,
                "StatusType": {"IsOperational": True},
            },
        ],
    }

    station = parse_ocm_station(raw, ref_lat=-23.5505, ref_lon=-46.6333)
    assert station is not None
    assert station.id == 123456
    assert station.title == "Shopping Exemplo - G1"
    assert station.operator == "Tupinambá"
    assert station.address == "Av. Paulista, 1000 - São Paulo, SP"
    assert station.is_operational is True
    assert station.status_code == "operational"
    assert station.status_title == "Operational"
    assert station.is_free is False
    assert station.max_power_kw == 120.0
    assert station.is_fast_dc is True
    assert station.total_points == 3
    assert station.connector_categories == ["ccs2", "type2"]
    assert len(station.connectors) == 2
    assert station.connectors[0].category == "ccs2"
    assert station.connectors[0].quantity == 2
    assert station.connectors[0].current_type == "DC"
    assert station.connectors[1].category == "type2"
    assert station.connectors[1].quantity == 1
    assert station.connectors[1].current_type == "AC"
    assert (
        station.google_maps_url
        == "https://www.google.com/maps/dir/?api=1&destination=-23.5614,-46.6559"
    )
    assert station.waze_url == "https://waze.com/ul?ll=-23.5614,-46.6559&navigate=yes"


@pytest.mark.parametrize(
    ("conn", "expected_fast"),
    [
        ({"ConnectionTypeID": 33, "PowerKW": 50.0, "LevelID": 2, "CurrentTypeID": 20}, True),
        ({"ConnectionTypeID": 33, "PowerKW": None, "LevelID": 3, "CurrentTypeID": None}, True),
        ({"ConnectionTypeID": 33, "PowerKW": 40.0, "LevelID": 2, "CurrentTypeID": 30}, True),
        ({"ConnectionTypeID": 25, "PowerKW": 22.0, "LevelID": 2, "CurrentTypeID": 20}, False),
    ],
)
def test_parse_ocm_station_fast_dc_triggers(conn: dict, expected_fast: bool) -> None:
    raw = {
        "ID": 77,
        "AddressInfo": {"Title": "Teste", "Latitude": -23.55, "Longitude": -46.63},
        "Connections": [conn],
    }
    station = parse_ocm_station(raw, ref_lat=-23.55, ref_lon=-46.63)
    assert station is not None
    assert station.is_fast_dc is expected_fast


def test_parse_ocm_station_handles_nulls_and_skips_missing_coords() -> None:
    """Review Focus #1: null fields default safely; missing coordinates return None."""
    raw_nulls = {
        "ID": 999,
        "AddressInfo": {"Latitude": -23.55, "Longitude": -46.63, "Title": None},
        "OperatorInfo": None,
        "StatusType": None,
        "UsageType": None,
        "UsageCost": None,
        "Connections": None,
    }
    station = parse_ocm_station(raw_nulls, ref_lat=-23.55, ref_lon=-46.63)
    assert station is not None
    assert station.title == "OCM #999"
    assert station.operator is None
    assert station.is_operational is None
    assert station.status_code == "unknown"
    assert station.connectors == []
    assert station.max_power_kw is None
    assert station.is_fast_dc is False

    # Connection entries with null ConnectionType and PowerKW=0
    raw_zero_conn = {
        "ID": 1000,
        "AddressInfo": {"Title": "Posto Zero", "Latitude": -23.55, "Longitude": -46.63},
        "Connections": [
            {"ConnectionTypeID": None, "ConnectionType": None, "PowerKW": 0, "Quantity": None}
        ],
    }
    station_zero = parse_ocm_station(raw_zero_conn, ref_lat=-23.55, ref_lon=-46.63)
    assert station_zero is not None
    assert len(station_zero.connectors) == 1
    assert station_zero.connectors[0].category == "other"
    assert station_zero.connectors[0].power_kw is None
    assert station_zero.connectors[0].quantity == 1

    # Missing coordinates must return None
    raw_no_coords = {"ID": 1001, "AddressInfo": {"Title": "Sem Coords", "Latitude": None}}
    assert parse_ocm_station(raw_no_coords, ref_lat=-23.55, ref_lon=-46.63) is None
    assert parse_ocm_station({"ID": 1002}, ref_lat=-23.55, ref_lon=-46.63) is None


def test_parse_ocm_stations_sorts_by_distance() -> None:
    items = [
        {"ID": 1, "AddressInfo": {"Title": "Far", "Latitude": -23.60, "Longitude": -46.70}},
        {"ID": 2, "AddressInfo": {"Title": "Broken"}},
        {"ID": 3, "AddressInfo": {"Title": "Near", "Latitude": -23.551, "Longitude": -46.634}},
    ]
    stations = parse_ocm_stations(items, ref_lat=-23.5505, ref_lon=-46.6333)
    assert [s.id for s in stations] == [3, 1]
    assert stations[0].distance_km < stations[1].distance_km
