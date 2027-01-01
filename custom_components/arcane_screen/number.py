"""Per-screen playback levels shared with the PiPup controls."""
from homeassistant.components.number import NumberEntity, NumberMode
from homeassistant.const import PERCENTAGE
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect

from .const import DOMAIN, SIGNAL_VOLUME
from .manager import ScreenManager


async def async_setup_entry(hass, entry, async_add_entities):
    manager = hass.data[DOMAIN][entry.entry_id]
    async_add_entities(PlaybackVolume(manager, channel) for channel in manager.volumes)


class PlaybackVolume(NumberEntity):
    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_native_min_value = 0
    _attr_native_max_value = 400
    _attr_native_step = 10
    _attr_native_unit_of_measurement = PERCENTAGE
    _attr_mode = NumberMode.SLIDER

    def __init__(self, manager: ScreenManager, channel: str):
        self.manager = manager
        self.channel = channel
        self._attr_translation_key = f"{channel}_volume"
        self._attr_unique_id = f"{manager.entry.entry_id}_{channel}_volume"
        self._attr_icon = "mdi:bullhorn" if channel == "broadcast" else "mdi:phone-in-talk"
        self._attr_device_info = DeviceInfo(identifiers={(DOMAIN, manager.entry.entry_id)})

    async def async_added_to_hass(self) -> None:
        self.async_on_remove(async_dispatcher_connect(
            self.hass, SIGNAL_VOLUME.format(self.manager.entry.entry_id), self.async_write_ha_state
        ))

    @property
    def native_value(self) -> int:
        return self.manager.volumes[self.channel]

    async def async_set_native_value(self, value: float) -> None:
        await self.manager.async_set_volume(self.channel, round(value))
