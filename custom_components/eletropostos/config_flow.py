"""Config flow, reauth flow, and options flow for Eletropostos Próximos."""

from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult, OptionsFlow
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .api import (
    OpenChargeMapAuthError,
    OpenChargeMapClient,
    OpenChargeMapConnectionError,
    OpenChargeMapRateLimitError,
)
from .const import (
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
    DEFAULT_ENABLE_GEO_LOCATION,
    DEFAULT_LOCATION_MODE,
    DEFAULT_MAX_RESULTS,
    DEFAULT_MIN_DISTANCE_M,
    DEFAULT_NAME,
    DEFAULT_RADIUS_KM,
    DEFAULT_SCAN_INTERVAL_MIN,
    DOMAIN,
    FALLBACK_VALIDATION_LAT,
    FALLBACK_VALIDATION_LON,
    LOCATION_MODE_ENTITY,
    LOCATION_MODE_HOME,
    LOCATION_MODE_MANUAL,
    LOCATION_MODES,
    MAX_MAX_RESULTS,
    MAX_MIN_DISTANCE_M,
    MAX_RADIUS_KM,
    MAX_SCAN_INTERVAL_MIN,
    MIN_MAX_RESULTS,
    MIN_MIN_DISTANCE_M,
    MIN_RADIUS_KM,
    MIN_SCAN_INTERVAL_MIN,
)

_LOGGER = logging.getLogger(__name__)


async def _validate_api_key(hass: HomeAssistant, api_key: str) -> str | None:
    """Validate API key against Open Charge Map; returns error key or None."""
    key = api_key.strip()
    if not key:
        return "invalid_auth"
    session = async_get_clientsession(hass)
    client = OpenChargeMapClient(session, key)
    lat = getattr(hass.config, "latitude", None)
    lon = getattr(hass.config, "longitude", None)
    if lat is None or lon is None:
        lat, lon = FALLBACK_VALIDATION_LAT, FALLBACK_VALIDATION_LON
    try:
        await client.async_validate_api_key(latitude=float(lat), longitude=float(lon))
    except OpenChargeMapAuthError:
        return "invalid_auth"
    except (OpenChargeMapConnectionError, OpenChargeMapRateLimitError):
        return "cannot_connect"
    except Exception:
        _LOGGER.exception("Unexpected error validating Open Charge Map API key")
        return "unknown"
    return None


def _validate_location_input(user_input: dict[str, Any]) -> dict[str, str]:
    """Validate location mode, tracker entity, and manual coordinates."""
    errors: dict[str, str] = {}
    mode = user_input.get(CONF_LOCATION_MODE, DEFAULT_LOCATION_MODE)
    if mode == LOCATION_MODE_ENTITY:
        tracker = str(user_input.get(CONF_TRACKER_ENTITY) or "").strip()
        if not tracker:
            errors[CONF_TRACKER_ENTITY] = "tracker_required"
    elif mode == LOCATION_MODE_MANUAL:
        lat = user_input.get(CONF_LATITUDE)
        lon = user_input.get(CONF_LONGITUDE)
        try:
            lat_f = float(lat)  # type: ignore[arg-type]
            lon_f = float(lon)  # type: ignore[arg-type]
        except (TypeError, ValueError):
            errors["base"] = "invalid_coordinates"
        else:
            if not (-90.0 <= lat_f <= 90.0 and -180.0 <= lon_f <= 180.0):
                errors["base"] = "invalid_coordinates"
    return errors


def _build_location_schema(
    defaults: dict[str, Any], *, include_api_key: bool = False
) -> vol.Schema:
    fields: dict[Any, Any] = {}
    if include_api_key:
        fields[vol.Required(CONF_API_KEY, default=defaults.get(CONF_API_KEY, ""))] = TextSelector(
            TextSelectorConfig(type=TextSelectorType.PASSWORD)
        )

    fields[
        vol.Required(
            CONF_LOCATION_MODE,
            default=defaults.get(CONF_LOCATION_MODE, DEFAULT_LOCATION_MODE),
        )
    ] = SelectSelector(
        SelectSelectorConfig(
            options=LOCATION_MODES,
            mode=SelectSelectorMode.DROPDOWN,
            translation_key="location_mode",
        )
    )

    tracker_default = defaults.get(CONF_TRACKER_ENTITY)
    tracker_key = (
        vol.Optional(CONF_TRACKER_ENTITY, default=tracker_default)
        if tracker_default
        else vol.Optional(CONF_TRACKER_ENTITY)
    )
    fields[tracker_key] = EntitySelector(
        EntitySelectorConfig(domain=["device_tracker", "person"])
    )

    lat_default = defaults.get(CONF_LATITUDE)
    lon_default = defaults.get(CONF_LONGITUDE)
    fields[
        vol.Optional(CONF_LATITUDE, default=lat_default)
        if lat_default is not None
        else vol.Optional(CONF_LATITUDE)
    ] = NumberSelector(
        NumberSelectorConfig(min=-90, max=90, step=0.0001, mode=NumberSelectorMode.BOX)
    )
    fields[
        vol.Optional(CONF_LONGITUDE, default=lon_default)
        if lon_default is not None
        else vol.Optional(CONF_LONGITUDE)
    ] = NumberSelector(
        NumberSelectorConfig(min=-180, max=180, step=0.0001, mode=NumberSelectorMode.BOX)
    )

    fields[
        vol.Required(CONF_RADIUS_KM, default=defaults.get(CONF_RADIUS_KM, DEFAULT_RADIUS_KM))
    ] = NumberSelector(
        NumberSelectorConfig(
            min=MIN_RADIUS_KM,
            max=MAX_RADIUS_KM,
            step=1,
            unit_of_measurement="km",
            mode=NumberSelectorMode.BOX,
        )
    )
    fields[
        vol.Required(
            CONF_MAX_RESULTS, default=defaults.get(CONF_MAX_RESULTS, DEFAULT_MAX_RESULTS)
        )
    ] = NumberSelector(
        NumberSelectorConfig(
            min=MIN_MAX_RESULTS,
            max=MAX_MAX_RESULTS,
            step=1,
            mode=NumberSelectorMode.BOX,
        )
    )
    fields[
        vol.Required(
            CONF_MIN_DISTANCE_M,
            default=defaults.get(CONF_MIN_DISTANCE_M, DEFAULT_MIN_DISTANCE_M),
        )
    ] = NumberSelector(
        NumberSelectorConfig(
            min=MIN_MIN_DISTANCE_M,
            max=MAX_MIN_DISTANCE_M,
            step=50,
            unit_of_measurement="m",
            mode=NumberSelectorMode.BOX,
        )
    )
    fields[
        vol.Required(
            CONF_SCAN_INTERVAL_MIN,
            default=defaults.get(CONF_SCAN_INTERVAL_MIN, DEFAULT_SCAN_INTERVAL_MIN),
        )
    ] = NumberSelector(
        NumberSelectorConfig(
            min=MIN_SCAN_INTERVAL_MIN,
            max=MAX_SCAN_INTERVAL_MIN,
            step=5,
            unit_of_measurement="min",
            mode=NumberSelectorMode.BOX,
        )
    )
    fields[
        vol.Required(
            CONF_ENABLE_GEO_LOCATION,
            default=defaults.get(CONF_ENABLE_GEO_LOCATION, DEFAULT_ENABLE_GEO_LOCATION),
        )
    ] = BooleanSelector()

    return vol.Schema(fields)


class EletropostosConfigFlow(ConfigFlow, domain=DOMAIN):
    """Handle a config flow for Eletropostos Próximos."""

    VERSION = 1

    def __init__(self) -> None:
        super().__init__()
        self._user_data: dict[str, Any] = {}
        self._reauth_entry: ConfigEntry | None = None

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        return EletropostosOptionsFlow(config_entry)

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            api_key = str(user_input.get(CONF_API_KEY, "")).strip()
            name = str(user_input.get(CONF_NAME) or DEFAULT_NAME).strip() or DEFAULT_NAME
            assert self.hass is not None
            err = await _validate_api_key(self.hass, api_key)
            if err is None:
                self._user_data = {CONF_API_KEY: api_key, CONF_NAME: name}
                return await self.async_step_location()
            errors["base"] = err

        schema = vol.Schema(
            {
                vol.Required(CONF_API_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Optional(CONF_NAME, default=DEFAULT_NAME): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.TEXT)
                ),
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_location(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        defaults: dict[str, Any] = {}
        if self.hass is not None:
            defaults[CONF_LATITUDE] = getattr(self.hass.config, "latitude", None)
            defaults[CONF_LONGITUDE] = getattr(self.hass.config, "longitude", None)

        if user_input is not None:
            errors = _validate_location_input(user_input)
            if not errors:
                data = {
                    CONF_API_KEY: self._user_data[CONF_API_KEY],
                    CONF_LOCATION_MODE: user_input[CONF_LOCATION_MODE],
                    CONF_TRACKER_ENTITY: user_input.get(CONF_TRACKER_ENTITY) or None,
                    CONF_LATITUDE: user_input.get(CONF_LATITUDE),
                    CONF_LONGITUDE: user_input.get(CONF_LONGITUDE),
                    CONF_RADIUS_KM: int(user_input[CONF_RADIUS_KM]),
                    CONF_MAX_RESULTS: int(user_input[CONF_MAX_RESULTS]),
                    CONF_MIN_DISTANCE_M: int(user_input[CONF_MIN_DISTANCE_M]),
                    CONF_SCAN_INTERVAL_MIN: int(user_input[CONF_SCAN_INTERVAL_MIN]),
                    CONF_ENABLE_GEO_LOCATION: bool(user_input[CONF_ENABLE_GEO_LOCATION]),
                }
                return self.async_create_entry(
                    title=self._user_data.get(CONF_NAME, DEFAULT_NAME),
                    data=data,
                )
            defaults.update(user_input)

        return self.async_show_form(
            step_id="location",
            data_schema=_build_location_schema(defaults),
            errors=errors,
        )

    async def async_step_reauth(self, entry_data: dict[str, Any]) -> ConfigFlowResult:
        assert self.hass is not None
        entry_id = self.context.get("entry_id")
        self._reauth_entry = (
            self.hass.config_entries.async_get_entry(entry_id) if entry_id else None
        )
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            api_key = str(user_input.get(CONF_API_KEY, "")).strip()
            assert self.hass is not None
            err = await _validate_api_key(self.hass, api_key)
            if err is None and self._reauth_entry is not None:
                updated_data = {**self._reauth_entry.data, CONF_API_KEY: api_key}
                updated_options = dict(self._reauth_entry.options)
                updated_options.pop(CONF_API_KEY, None)
                self.hass.config_entries.async_update_entry(
                    self._reauth_entry, data=updated_data, options=updated_options
                )
                await self.hass.config_entries.async_reload(self._reauth_entry.entry_id)
                return self.async_abort(reason="reauth_successful")
            errors["base"] = err or "unknown"

        schema = vol.Schema(
            {
                vol.Required(CONF_API_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                )
            }
        )
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=schema, errors=errors
        )


class EletropostosOptionsFlow(OptionsFlow):
    """Handle options flow for Eletropostos Próximos."""

    def __init__(self, config_entry: ConfigEntry) -> None:
        super().__init__(config_entry)

    async def async_step_init(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        current = {**self.config_entry.data, **self.config_entry.options}
        errors: dict[str, str] = {}

        if user_input is not None:
            errors = _validate_location_input(user_input)
            new_key = str(user_input.get(CONF_API_KEY, "")).strip()
            old_key = str(current.get(CONF_API_KEY, "")).strip()
            if not errors and new_key != old_key:
                assert self.hass is not None
                err = await _validate_api_key(self.hass, new_key)
                if err is not None:
                    errors["base"] = err

            if not errors:
                cleaned = {
                    CONF_API_KEY: new_key,
                    CONF_LOCATION_MODE: user_input[CONF_LOCATION_MODE],
                    CONF_TRACKER_ENTITY: user_input.get(CONF_TRACKER_ENTITY) or None,
                    CONF_LATITUDE: user_input.get(CONF_LATITUDE),
                    CONF_LONGITUDE: user_input.get(CONF_LONGITUDE),
                    CONF_RADIUS_KM: int(user_input[CONF_RADIUS_KM]),
                    CONF_MAX_RESULTS: int(user_input[CONF_MAX_RESULTS]),
                    CONF_MIN_DISTANCE_M: int(user_input[CONF_MIN_DISTANCE_M]),
                    CONF_SCAN_INTERVAL_MIN: int(user_input[CONF_SCAN_INTERVAL_MIN]),
                    CONF_ENABLE_GEO_LOCATION: bool(user_input[CONF_ENABLE_GEO_LOCATION]),
                }
                return self.async_create_entry(title="", data=cleaned)
            current.update(user_input)

        return self.async_show_form(
            step_id="init",
            data_schema=_build_location_schema(current, include_api_key=True),
            errors=errors,
        )
