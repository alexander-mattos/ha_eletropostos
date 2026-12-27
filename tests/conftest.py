"""Pytest configuration and lightweight Home Assistant stubs for local testing."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
import sys
import types
from typing import Any, Callable, Generic, TypeVar


def _install_voluptuous_stub() -> None:
    if "voluptuous" in sys.modules:
        return
    try:
        __import__("voluptuous")
        return
    except ImportError:
        pass

    vol = types.ModuleType("voluptuous")

    class Invalid(Exception):
        pass

    class Marker:
        def __init__(
            self, schema: Any, default: Any = None, description: Any = None
        ) -> None:
            self.schema = schema
            self.default = default
            self.description = description

        def __hash__(self) -> int:
            return hash((type(self), self.schema))

        def __eq__(self, other: object) -> bool:
            return isinstance(other, Marker) and self.schema == other.schema

    class Required(Marker):
        pass

    class Optional(Marker):
        pass

    class Schema:
        def __init__(self, schema: Any, extra: Any = None) -> None:
            self.schema = schema
            self.extra = extra

        def __call__(self, data: Any) -> Any:
            return data

    class All:
        def __init__(self, *validators: Any) -> None:
            self.validators = validators

    class Range:
        def __init__(self, min: Any = None, max: Any = None) -> None:
            self.min = min
            self.max = max

    class In:
        def __init__(self, container: Any) -> None:
            self.container = container

    vol.Invalid = Invalid
    vol.Required = Required
    vol.Optional = Optional
    vol.Schema = Schema
    vol.All = All
    vol.Range = Range
    vol.In = In
    vol.Coerce = lambda t: t
    vol.ALLOW_EXTRA = "ALLOW_EXTRA"
    sys.modules["voluptuous"] = vol


def _install_homeassistant_stubs() -> None:
    if "homeassistant" in sys.modules:
        return
    try:
        __import__("homeassistant")
        return
    except ImportError:
        pass

    def _make_mod(name: str) -> types.ModuleType:
        mod = types.ModuleType(name)
        sys.modules[name] = mod
        parts = name.split(".")
        if len(parts) > 1:
            parent = sys.modules[".".join(parts[:-1])]
            setattr(parent, parts[-1], mod)
        return mod

    ha = _make_mod("homeassistant")
    _make_mod("homeassistant.components")
    _make_mod("homeassistant.helpers")
    _make_mod("homeassistant.util")

    # homeassistant.const
    ha_const = _make_mod("homeassistant.const")
    ha_const.UnitOfLength = types.SimpleNamespace(KILOMETERS="km")
    ha_const.ATTR_LATITUDE = "latitude"
    ha_const.ATTR_LONGITUDE = "longitude"
    ha_const.ATTR_FRIENDLY_NAME = "friendly_name"
    ha_const.STATE_UNAVAILABLE = "unavailable"
    ha_const.STATE_UNKNOWN = "unknown"

    # homeassistant.exceptions
    ha_exc = _make_mod("homeassistant.exceptions")

    class HomeAssistantError(Exception):
        pass

    class ConfigEntryAuthFailed(HomeAssistantError):
        pass

    class ConfigEntryNotReady(HomeAssistantError):
        pass

    ha_exc.HomeAssistantError = HomeAssistantError
    ha_exc.ConfigEntryAuthFailed = ConfigEntryAuthFailed
    ha_exc.ConfigEntryNotReady = ConfigEntryNotReady

    # homeassistant.util.dt
    ha_dt = _make_mod("homeassistant.util.dt")
    ha_dt.utcnow = lambda: datetime.now(timezone.utc)

    # homeassistant.core
    ha_core = _make_mod("homeassistant.core")

    def callback(func: Callable[..., Any]) -> Callable[..., Any]:
        return func

    @dataclass
    class State:
        entity_id: str
        state: str
        attributes: dict[str, Any] = field(default_factory=dict)

    @dataclass
    class Event:
        event_type: str
        data: dict[str, Any] = field(default_factory=dict)

    class StateMachine:
        def __init__(self) -> None:
            self._states: dict[str, State] = {}

        def get(self, entity_id: str) -> State | None:
            return self._states.get(entity_id)

        def async_set(
            self, entity_id: str, new_state: str, attributes: dict[str, Any] | None = None
        ) -> None:
            self._states[entity_id] = State(entity_id, new_state, dict(attributes or {}))

    class ServiceRegistry:
        def __init__(self) -> None:
            self._services: dict[tuple[str, str], Callable[..., Any]] = {}

        def has_service(self, domain: str, service: str) -> bool:
            return (domain, service) in self._services

        def async_register(
            self,
            domain: str,
            service: str,
            handler: Callable[..., Any],
            schema: Any = None,
        ) -> None:
            self._services[(domain, service)] = handler

        async def async_call(
            self, domain: str, service: str, service_data: dict[str, Any] | None = None
        ) -> Any:
            handler = self._services[(domain, service)]
            call = types.SimpleNamespace(data=dict(service_data or {}))
            res = handler(call)
            if asyncio.iscoroutine(res):
                return await res
            return res

    class ConfigEntriesManager:
        def __init__(self) -> None:
            self.forwarded: list[tuple[str, list[str]]] = []
            self.unloaded: list[tuple[str, list[str]]] = []
            self.reloaded: list[str] = []
            self.updated: list[tuple[Any, dict[str, Any]]] = []
            self._entries: dict[str, Any] = {}

        def async_get_entry(self, entry_id: str) -> Any:
            return self._entries.get(entry_id)

        async def async_forward_entry_setups(self, entry: Any, platforms: list[str]) -> None:
            self.forwarded.append((entry.entry_id, list(platforms)))

        async def async_unload_platforms(self, entry: Any, platforms: list[str]) -> bool:
            self.unloaded.append((entry.entry_id, list(platforms)))
            return True

        async def async_reload(self, entry_id: str) -> None:
            self.reloaded.append(entry_id)

        def async_update_entry(
            self, entry: Any, *, data: dict[str, Any] | None = None, options: dict[str, Any] | None = None
        ) -> None:
            if data is not None:
                entry.data = dict(data)
            if options is not None:
                entry.options = dict(options)
            self.updated.append((entry, dict(entry.data)))

    class FakeHTTP:
        def __init__(self) -> None:
            self.static_paths: list[Any] = []

        async def async_register_static_paths(self, configs: list[Any]) -> None:
            self.static_paths.extend(configs)

    class HomeAssistant:
        def __init__(self) -> None:
            self.data: dict[str, Any] = {}
            self.states = StateMachine()
            self.services = ServiceRegistry()
            self.config_entries = ConfigEntriesManager()
            self.http = FakeHTTP()
            self.config = types.SimpleNamespace(
                latitude=-23.5505,
                longitude=-46.6333,
                location_name="Casa",
            )
            self._tasks: list[asyncio.Task[Any]] = []
            self._ws_commands: dict[str, Callable[..., Any]] = {}
            self._extra_js_urls: list[str] = []
            self._state_listeners: dict[str, list[Callable[..., Any]]] = {}
            self._scheduled_callbacks: list[tuple[float, Callable[..., Any]]] = []

        def async_create_task(self, coro: Any) -> asyncio.Task[Any]:
            task = asyncio.create_task(coro)
            self._tasks.append(task)
            return task

        async def async_block_till_done(self) -> None:
            if self._tasks:
                pending = [t for t in self._tasks if not t.done()]
                if pending:
                    await asyncio.gather(*pending, return_exceptions=True)

    ha_core.HomeAssistant = HomeAssistant
    ha_core.State = State
    ha_core.Event = Event
    ha_core.ServiceCall = types.SimpleNamespace
    ha_core.callback = callback

    # homeassistant.config_entries
    ha_ce = _make_mod("homeassistant.config_entries")

    @dataclass
    class ConfigEntry:
        entry_id: str = "test_entry_1"
        title: str = "Eletropostos"
        data: dict[str, Any] = field(default_factory=dict)
        options: dict[str, Any] = field(default_factory=dict)
        version: int = 1
        _unload_callbacks: list[Callable[[], Any]] = field(default_factory=list)
        _update_listeners: list[Callable[..., Any]] = field(default_factory=list)

        def async_on_unload(self, func: Callable[[], Any]) -> None:
            self._unload_callbacks.append(func)

        def add_update_listener(self, listener: Callable[..., Any]) -> Callable[[], None]:
            self._update_listeners.append(listener)

            def _remove() -> None:
                if listener in self._update_listeners:
                    self._update_listeners.remove(listener)

            return _remove

        def run_unload_callbacks(self) -> None:
            for cb in list(self._unload_callbacks):
                cb()
            self._unload_callbacks.clear()

    class ConfigFlow:
        VERSION = 1

        def __init_subclass__(cls, domain: str | None = None, **kwargs: Any) -> None:
            super().__init_subclass__(**kwargs)
            if domain is not None:
                cls.domain = domain

        def __init__(self) -> None:
            self.hass: HomeAssistant | None = None
            self.context: dict[str, Any] = {}

        def async_show_form(
            self,
            *,
            step_id: str,
            data_schema: Any = None,
            errors: dict[str, str] | None = None,
            description_placeholders: dict[str, str] | None = None,
        ) -> dict[str, Any]:
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
                "description_placeholders": description_placeholders or {},
            }

        def async_create_entry(
            self, *, title: str, data: dict[str, Any], options: dict[str, Any] | None = None
        ) -> dict[str, Any]:
            return {
                "type": "create_entry",
                "title": title,
                "data": data,
                "options": options or {},
            }

        def async_abort(self, *, reason: str) -> dict[str, Any]:
            return {"type": "abort", "reason": reason}

    class OptionsFlow:
        def __init__(self) -> None:
            self._config_entry: ConfigEntry | None = None
            self.hass: HomeAssistant | None = None

        @property
        def config_entry(self) -> ConfigEntry:
            assert self._config_entry is not None
            return self._config_entry

        def async_show_form(
            self,
            *,
            step_id: str,
            data_schema: Any = None,
            errors: dict[str, str] | None = None,
        ) -> dict[str, Any]:
            return {
                "type": "form",
                "step_id": step_id,
                "data_schema": data_schema,
                "errors": errors or {},
            }

        def async_create_entry(self, *, title: str = "", data: dict[str, Any]) -> dict[str, Any]:
            return {"type": "create_entry", "title": title, "data": data}

    ha_ce.ConfigEntry = ConfigEntry
    ha_ce.ConfigFlow = ConfigFlow
    ha_ce.OptionsFlow = OptionsFlow
    ha_ce.ConfigFlowResult = dict[str, Any]

    # homeassistant.helpers.aiohttp_client
    ha_aio = _make_mod("homeassistant.helpers.aiohttp_client")
    ha_aio.async_get_clientsession = lambda hass: getattr(hass, "_clientsession", None)

    # homeassistant.helpers.device_registry
    ha_dr = _make_mod("homeassistant.helpers.device_registry")

    @dataclass
    class DeviceInfo:
        identifiers: set[tuple[str, str]] | None = None
        name: str | None = None
        manufacturer: str | None = None
        model: str | None = None
        entry_type: Any = None

    ha_dr.DeviceInfo = DeviceInfo
    ha_dr.DeviceEntryType = types.SimpleNamespace(SERVICE="service")

    # homeassistant.helpers.entity_platform
    ha_ep = _make_mod("homeassistant.helpers.entity_platform")
    ha_ep.AddEntitiesCallback = Callable[..., Any]

    # homeassistant.helpers.event
    ha_evt = _make_mod("homeassistant.helpers.event")

    def async_track_state_change_event(
        hass: HomeAssistant, entity_ids: list[str] | str, action: Callable[[Event], Any]
    ) -> Callable[[], None]:
        ids = [entity_ids] if isinstance(entity_ids, str) else list(entity_ids)
        for eid in ids:
            hass._state_listeners.setdefault(eid, []).append(action)

        def _unsub() -> None:
            for eid in ids:
                listeners = hass._state_listeners.get(eid, [])
                if action in listeners:
                    listeners.remove(action)

        return _unsub

    def async_call_later(
        hass: HomeAssistant, delay: float, action: Callable[[Any], Any]
    ) -> Callable[[], None]:
        entry = (delay, action)
        hass._scheduled_callbacks.append(entry)

        def _cancel() -> None:
            if entry in hass._scheduled_callbacks:
                hass._scheduled_callbacks.remove(entry)

        return _cancel

    ha_evt.async_track_state_change_event = async_track_state_change_event
    ha_evt.async_call_later = async_call_later

    # homeassistant.helpers.selector
    ha_sel = _make_mod("homeassistant.helpers.selector")

    class _BaseSelector:
        def __init__(self, *args: Any, **kwargs: Any) -> None:
            self.args = args
            self.kwargs = kwargs

    class NumberSelectorConfig(dict):
        def __init__(self, **kwargs: Any) -> None:
            super().__init__(**kwargs)

    class NumberSelector(_BaseSelector):
        def __init__(self, config: dict[str, Any] | None = None) -> None:
            cfg = dict(config or {})
            step = cfg.get("step", 1)
            if step != "any":
                step_f = float(step)
                if step_f < 1e-3:
                    raise ValueError(
                        f"NumberSelector step must be 'any' or >= 0.001, got {step}"
                    )
            self.config = cfg
            super().__init__(cfg)

    for cls_name in (
        "EntitySelector",
        "EntitySelectorConfig",
        "SelectSelector",
        "SelectSelectorConfig",
        "TextSelector",
        "TextSelectorConfig",
        "BooleanSelector",
    ):
        setattr(ha_sel, cls_name, type(cls_name, (_BaseSelector,), {}))

    ha_sel.NumberSelector = NumberSelector
    ha_sel.NumberSelectorConfig = NumberSelectorConfig

    ha_sel.SelectSelectorMode = types.SimpleNamespace(DROPDOWN="dropdown", LIST="list")
    ha_sel.NumberSelectorMode = types.SimpleNamespace(BOX="box", SLIDER="slider")
    ha_sel.TextSelectorType = types.SimpleNamespace(PASSWORD="password", TEXT="text")

    # homeassistant.helpers.update_coordinator
    ha_uc = _make_mod("homeassistant.helpers.update_coordinator")
    _T = TypeVar("_T")

    class UpdateFailed(Exception):
        pass

    class DataUpdateCoordinator(Generic[_T]):
        def __init__(
            self,
            hass: HomeAssistant,
            logger: Any,
            *,
            name: str,
            update_interval: timedelta | None = None,
            config_entry: ConfigEntry | None = None,
        ) -> None:
            self.hass = hass
            self.logger = logger
            self.name = name
            self.update_interval = update_interval
            self.config_entry = config_entry
            self.data: _T | None = None
            self.last_update_success: bool = True
            self._listeners: list[Callable[[], None]] = []

        def async_add_listener(self, update_callback: Callable[[], None]) -> Callable[[], None]:
            self._listeners.append(update_callback)

            def _remove() -> None:
                if update_callback in self._listeners:
                    self._listeners.remove(update_callback)

            return _remove

        def async_update_listeners(self) -> None:
            for cb in list(self._listeners):
                cb()

        async def _async_update_data(self) -> _T:
            raise NotImplementedError

        async def async_refresh(self) -> None:
            try:
                self.data = await self._async_update_data()
                self.last_update_success = True
            except ConfigEntryAuthFailed:
                self.last_update_success = False
                raise
            except UpdateFailed:
                self.last_update_success = False
            self.async_update_listeners()

        async def async_config_entry_first_refresh(self) -> None:
            try:
                self.data = await self._async_update_data()
                self.last_update_success = True
            except ConfigEntryAuthFailed:
                self.last_update_success = False
                raise
            except UpdateFailed as err:
                self.last_update_success = False
                raise ConfigEntryNotReady(str(err)) from err
            self.async_update_listeners()

        async def async_request_refresh(self) -> None:
            await self.async_refresh()

    class CoordinatorEntity(Generic[_T]):
        def __init__(self, coordinator: DataUpdateCoordinator[_T]) -> None:
            self.coordinator = coordinator

        @property
        def available(self) -> bool:
            return self.coordinator.last_update_success

    ha_uc.DataUpdateCoordinator = DataUpdateCoordinator
    ha_uc.CoordinatorEntity = CoordinatorEntity
    ha_uc.UpdateFailed = UpdateFailed

    # homeassistant.components.http
    ha_http = _make_mod("homeassistant.components.http")

    @dataclass
    class StaticPathConfig:
        url_path: str
        path: str
        cache_headers: bool = True

    ha_http.StaticPathConfig = StaticPathConfig

    # homeassistant.components.frontend
    ha_fe = _make_mod("homeassistant.components.frontend")

    def add_extra_js_url(hass: HomeAssistant, url: str, es5: bool = False) -> None:
        if url not in hass._extra_js_urls:
            hass._extra_js_urls.append(url)

    def remove_extra_js_url(hass: HomeAssistant, url: str, es5: bool = False) -> None:
        if url in hass._extra_js_urls:
            hass._extra_js_urls.remove(url)

    ha_fe.add_extra_js_url = add_extra_js_url
    ha_fe.remove_extra_js_url = remove_extra_js_url

    # homeassistant.components.sensor
    ha_sensor = _make_mod("homeassistant.components.sensor")
    ha_sensor.SensorDeviceClass = types.SimpleNamespace(DISTANCE="distance")
    ha_sensor.SensorStateClass = types.SimpleNamespace(MEASUREMENT="measurement")

    class SensorEntity:
        _attr_has_entity_name: bool = False
        _attr_translation_key: str | None = None
        _attr_unique_id: str | None = None
        _attr_device_info: Any = None
        _attr_device_class: Any = None
        _attr_state_class: Any = None
        _attr_native_unit_of_measurement: str | None = None
        _attr_icon: str | None = None

        @property
        def has_entity_name(self) -> bool:
            return self._attr_has_entity_name

        @property
        def translation_key(self) -> str | None:
            return self._attr_translation_key

        @property
        def unique_id(self) -> str | None:
            return self._attr_unique_id

        @property
        def device_info(self) -> Any:
            return self._attr_device_info

        @property
        def device_class(self) -> Any:
            return self._attr_device_class

        @property
        def native_unit_of_measurement(self) -> str | None:
            return self._attr_native_unit_of_measurement

    ha_sensor.SensorEntity = SensorEntity

    # homeassistant.components.button
    ha_button = _make_mod("homeassistant.components.button")

    class ButtonEntity:
        _attr_has_entity_name: bool = False
        _attr_translation_key: str | None = None
        _attr_unique_id: str | None = None
        _attr_device_info: Any = None
        _attr_icon: str | None = None

        @property
        def has_entity_name(self) -> bool:
            return self._attr_has_entity_name

        @property
        def translation_key(self) -> str | None:
            return self._attr_translation_key

        @property
        def unique_id(self) -> str | None:
            return self._attr_unique_id

        @property
        def device_info(self) -> Any:
            return self._attr_device_info

        async def async_press(self) -> None:
            raise NotImplementedError

    ha_button.ButtonEntity = ButtonEntity

    # homeassistant.components.geo_location
    ha_geo = _make_mod("homeassistant.components.geo_location")

    class GeolocationEvent:
        _attr_unique_id: str | None = None
        _attr_source: str | None = None
        _attr_icon: str | None = None
        _attr_unit_of_measurement: str | None = None
        _removed_with_force: bool | None = None
        _state_written_count: int = 0

        @property
        def unique_id(self) -> str | None:
            return self._attr_unique_id

        @property
        def source(self) -> str | None:
            return self._attr_source

        def async_write_ha_state(self) -> None:
            self._state_written_count += 1

        async def async_remove(self, *, force_remove: bool = False) -> None:
            self._removed_with_force = force_remove

    ha_geo.GeolocationEvent = GeolocationEvent

    # homeassistant.components.websocket_api
    ha_ws = _make_mod("homeassistant.components.websocket_api")

    def websocket_command(schema: dict[str, Any]) -> Callable[[Callable[..., Any]], Callable[..., Any]]:
        def _decorator(func: Callable[..., Any]) -> Callable[..., Any]:
            func._ws_schema = schema
            return func

        return _decorator

    def async_response(func: Callable[..., Any]) -> Callable[..., Any]:
        return func

    def async_register_command(hass: HomeAssistant, command: Callable[..., Any]) -> None:
        schema = getattr(command, "_ws_schema", {})
        cmd_type = None
        for key, val in schema.items():
            if key == "type" or getattr(key, "schema", None) == "type":
                cmd_type = val
                break
        if isinstance(cmd_type, str):
            hass._ws_commands[cmd_type] = command

    class ActiveConnection:
        def __init__(self) -> None:
            self.results: list[tuple[int, Any]] = []
            self.errors: list[tuple[int, str, str]] = []

        def send_result(self, msg_id: int, payload: Any = None) -> None:
            self.results.append((msg_id, payload))

        def send_error(self, msg_id: int, code: str, message: str) -> None:
            self.errors.append((msg_id, code, message))

    ha_ws.websocket_command = websocket_command
    ha_ws.async_response = async_response
    ha_ws.async_register_command = async_register_command
    ha_ws.ActiveConnection = ActiveConnection


_install_voluptuous_stub()
_install_homeassistant_stubs()
