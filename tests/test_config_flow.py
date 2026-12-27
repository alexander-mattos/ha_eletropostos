"""Tests for ConfigFlow, OptionsFlow, Reauth, and translation JSON files."""

from __future__ import annotations

import json
from pathlib import Path
from unittest.mock import AsyncMock, patch

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant

from custom_components.eletropostos.api import (
    OpenChargeMapAuthError,
    OpenChargeMapConnectionError,
)
from custom_components.eletropostos.config_flow import (
    EletropostosConfigFlow,
    EletropostosOptionsFlow,
)
from custom_components.eletropostos.const import (
    CONF_API_KEY,
    CONF_ENABLE_GEO_LOCATION,
    CONF_LATITUDE,
    CONF_LOCATION_MODE,
    CONF_LONGITUDE,
    CONF_MAX_RESULTS,
    CONF_MIN_DISTANCE_M,
    CONF_NAME,
    CONF_RADIUS_KM,
    CONF_SCAN_INTERVAL_MIN,
    CONF_TRACKER_ENTITY,
    LOCATION_MODE_ENTITY,
    LOCATION_MODE_MANUAL,
)


async def test_user_flow_entity_mode_happy_path() -> None:
    hass = HomeAssistant()
    flow = EletropostosConfigFlow()
    flow.hass = hass

    step1_form = await flow.async_step_user(None)
    assert step1_form["type"] == "form"
    assert step1_form["step_id"] == "user"

    with patch(
        "custom_components.eletropostos.config_flow.OpenChargeMapClient.async_validate_api_key",
        new=AsyncMock(return_value=None),
    ):
        step2_form = await flow.async_step_user(
            {CONF_API_KEY: "valid-key", CONF_NAME: "Meu Carro"}
        )
    assert step2_form["type"] == "form"
    assert step2_form["step_id"] == "location"

    result = await flow.async_step_location(
        {
            CONF_LOCATION_MODE: LOCATION_MODE_ENTITY,
            CONF_TRACKER_ENTITY: "device_tracker.meu_carro",
            CONF_RADIUS_KM: 20,
            CONF_MAX_RESULTS: 30,
            CONF_MIN_DISTANCE_M: 750,
            CONF_SCAN_INTERVAL_MIN: 15,
            CONF_ENABLE_GEO_LOCATION: True,
        }
    )
    assert result["type"] == "create_entry"
    assert result["title"] == "Meu Carro"
    assert result["data"][CONF_API_KEY] == "valid-key"
    assert result["data"][CONF_TRACKER_ENTITY] == "device_tracker.meu_carro"
    assert result["data"][CONF_RADIUS_KM] == 20


async def test_user_flow_invalid_auth_and_cannot_connect() -> None:
    hass = HomeAssistant()
    flow = EletropostosConfigFlow()
    flow.hass = hass

    with patch(
        "custom_components.eletropostos.config_flow.OpenChargeMapClient.async_validate_api_key",
        new=AsyncMock(side_effect=OpenChargeMapAuthError("401")),
    ):
        res_auth = await flow.async_step_user({CONF_API_KEY: "bad", CONF_NAME: "EV"})
    assert res_auth["type"] == "form"
    assert res_auth["errors"]["base"] == "invalid_auth"

    with patch(
        "custom_components.eletropostos.config_flow.OpenChargeMapClient.async_validate_api_key",
        new=AsyncMock(side_effect=OpenChargeMapConnectionError("timeout")),
    ):
        res_conn = await flow.async_step_user({CONF_API_KEY: "key", CONF_NAME: "EV"})
    assert res_conn["type"] == "form"
    assert res_conn["errors"]["base"] == "cannot_connect"


async def test_location_step_validates_tracker_and_manual_coords() -> None:
    hass = HomeAssistant()
    flow = EletropostosConfigFlow()
    flow.hass = hass
    flow._user_data = {CONF_API_KEY: "k", CONF_NAME: "EV"}

    res_missing_tracker = await flow.async_step_location(
        {
            CONF_LOCATION_MODE: LOCATION_MODE_ENTITY,
            CONF_TRACKER_ENTITY: "",
            CONF_RADIUS_KM: 15,
            CONF_MAX_RESULTS: 25,
            CONF_MIN_DISTANCE_M: 500,
            CONF_SCAN_INTERVAL_MIN: 30,
            CONF_ENABLE_GEO_LOCATION: True,
        }
    )
    assert res_missing_tracker["type"] == "form"
    assert res_missing_tracker["errors"][CONF_TRACKER_ENTITY] == "tracker_required"

    res_bad_coords = await flow.async_step_location(
        {
            CONF_LOCATION_MODE: LOCATION_MODE_MANUAL,
            CONF_LATITUDE: 120.0,
            CONF_LONGITUDE: -46.63,
            CONF_RADIUS_KM: 15,
            CONF_MAX_RESULTS: 25,
            CONF_MIN_DISTANCE_M: 500,
            CONF_SCAN_INTERVAL_MIN: 30,
            CONF_ENABLE_GEO_LOCATION: True,
        }
    )
    assert res_bad_coords["type"] == "form"
    assert res_bad_coords["errors"]["base"] == "invalid_coordinates"


async def test_options_flow_updates_settings_and_validates_changed_key() -> None:
    hass = HomeAssistant()
    entry = ConfigEntry(
        entry_id="e1",
        title="EV",
        data={
            CONF_API_KEY: "old-key",
            CONF_LOCATION_MODE: LOCATION_MODE_ENTITY,
            CONF_TRACKER_ENTITY: "device_tracker.car1",
            CONF_RADIUS_KM: 15,
            CONF_MAX_RESULTS: 25,
            CONF_MIN_DISTANCE_M: 500,
            CONF_SCAN_INTERVAL_MIN: 30,
            CONF_ENABLE_GEO_LOCATION: True,
        },
    )
    options_flow = EletropostosConfigFlow.async_get_options_flow(entry)
    options_flow._config_entry = entry  # set by HA core in 2024.11+
    options_flow.hass = hass

    with patch(
        "custom_components.eletropostos.config_flow.OpenChargeMapClient.async_validate_api_key",
        new=AsyncMock(side_effect=OpenChargeMapAuthError("bad")),
    ):
        err_res = await options_flow.async_step_init(
            {
                CONF_API_KEY: "wrong-new-key",
                CONF_LOCATION_MODE: LOCATION_MODE_ENTITY,
                CONF_TRACKER_ENTITY: "device_tracker.car2",
                CONF_RADIUS_KM: 25,
                CONF_MAX_RESULTS: 20,
                CONF_MIN_DISTANCE_M: 400,
                CONF_SCAN_INTERVAL_MIN: 15,
                CONF_ENABLE_GEO_LOCATION: False,
            }
        )
    assert err_res["type"] == "form"
    assert err_res["errors"]["base"] == "invalid_auth"

    with patch(
        "custom_components.eletropostos.config_flow.OpenChargeMapClient.async_validate_api_key",
        new=AsyncMock(return_value=None),
    ) as validate_mock:
        ok_res = await options_flow.async_step_init(
            {
                CONF_API_KEY: "new-valid-key",
                CONF_LOCATION_MODE: LOCATION_MODE_ENTITY,
                CONF_TRACKER_ENTITY: "device_tracker.car2",
                CONF_RADIUS_KM: 25,
                CONF_MAX_RESULTS: 20,
                CONF_MIN_DISTANCE_M: 400,
                CONF_SCAN_INTERVAL_MIN: 15,
                CONF_ENABLE_GEO_LOCATION: False,
            }
        )
    assert validate_mock.await_count == 1
    assert ok_res["type"] == "create_entry"
    assert ok_res["data"][CONF_RADIUS_KM] == 25
    assert ok_res["data"][CONF_ENABLE_GEO_LOCATION] is False
    assert ok_res["data"][CONF_API_KEY] == "new-valid-key"


async def test_reauth_flow_updates_api_key() -> None:
    hass = HomeAssistant()
    entry = ConfigEntry(
        entry_id="e1",
        title="EV",
        data={CONF_API_KEY: "expired-key", CONF_LOCATION_MODE: LOCATION_MODE_ENTITY},
    )
    hass.config_entries._entries["e1"] = entry

    flow = EletropostosConfigFlow()
    flow.hass = hass
    flow.context = {"entry_id": "e1"}

    form = await flow.async_step_reauth(entry.data)
    assert form["type"] == "form"
    assert form["step_id"] == "reauth_confirm"

    with patch(
        "custom_components.eletropostos.config_flow.OpenChargeMapClient.async_validate_api_key",
        new=AsyncMock(return_value=None),
    ):
        done = await flow.async_step_reauth_confirm({CONF_API_KEY: "fresh-key"})

    assert done["type"] == "abort"
    assert done["reason"] == "reauth_successful"
    assert entry.data[CONF_API_KEY] == "fresh-key"
    assert "e1" in hass.config_entries.reloaded


def _extract_keys(obj: dict, prefix: str = "") -> set[str]:
    keys: set[str] = set()
    for k, v in obj.items():
        full = f"{prefix}.{k}" if prefix else k
        if isinstance(v, dict):
            keys |= _extract_keys(v, full)
        else:
            keys.add(full)
    return keys


def test_translation_files_valid_and_key_aligned() -> None:
    base = Path("custom_components/eletropostos")
    strings = json.loads((base / "strings.json").read_text(encoding="utf-8"))
    en = json.loads((base / "translations/en.json").read_text(encoding="utf-8"))
    pt_br = json.loads((base / "translations/pt-BR.json").read_text(encoding="utf-8"))

    strings_keys = _extract_keys(strings)
    assert strings_keys == _extract_keys(en)
    assert strings_keys == _extract_keys(pt_br)

    for entity_key in ("entity.sensor.nearby.name", "entity.sensor.nearest.name", "entity.sensor.nearest_fast.name", "entity.button.refresh.name"):
        assert entity_key in strings_keys


def test_location_schema_uses_ha_compatible_number_selector_steps() -> None:
    """Ensure every NumberSelector uses step='any' or >= 1e-3 (HA selector.py constraint)."""
    from homeassistant.helpers.selector import NumberSelector
    from custom_components.eletropostos.config_flow import _build_location_schema

    schema = _build_location_schema(
        {CONF_LATITUDE: -23.5505, CONF_LONGITUDE: -46.6333},
        include_api_key=True,
    )
    number_selectors = [
        val for val in schema.schema.values() if isinstance(val, NumberSelector)
    ]
    assert len(number_selectors) == 6
    for sel in number_selectors:
        step = sel.config.get("step", 1)
        assert step == "any" or float(step) >= 1e-3


def test_readme_documents_actual_ha_entity_ids() -> None:
    """Important #3: README must document HA-generated entity IDs from strings.json."""
    readme = Path("README.md").read_text(encoding="utf-8")
    assert "sensor.eletropostos_nearby_stations" in readme
    assert "sensor.<nome>_nearby_stations" in readme
    assert "sensor.<nome>_nearest_station" in readme
    assert "sensor.<nome>_nearest_fast_dc_station" in readme
    assert "button.<nome>_refresh_stations" in readme
    assert "sensor.eletropostos_nearby " not in readme
