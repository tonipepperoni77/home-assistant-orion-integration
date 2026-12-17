"""Thermal relief (heat and cool) switches and actions against real HA."""

from __future__ import annotations

import time
from typing import Any

from custom_components.orion_sleep.const import DOMAIN
from tests_ha.conftest import SERIAL_A, make_entry


def _attach_relief_client(client) -> list[tuple[str, tuple[Any, ...], dict[str, Any]]]:
    """Attach start/cancel thermal relief recorders to FakeClient."""
    recorded: list[tuple[str, tuple[Any, ...], dict[str, Any]]] = []

    async def start_thermal_relief(
        device_serial: str,
        zone_ids: list[str],
        duration_minutes: int,
        relief_type: str = "cool",
    ) -> dict[str, Any]:
        recorded.append(
            (
                "start",
                (device_serial, list(zone_ids), duration_minutes),
                {"relief_type": relief_type},
            )
        )
        return {"success": True}

    async def cancel_thermal_relief(
        device_serial: str, zone_ids: list[str]
    ) -> dict[str, Any]:
        recorded.append(("cancel", (device_serial, list(zone_ids)), {}))
        return {"success": True}

    client.start_thermal_relief = start_thermal_relief
    client.cancel_thermal_relief = cancel_thermal_relief
    return recorded


async def test_rapid_heat_and_cool_switches_send_matching_types(
    hass, patched, client
):
    """Turning Rapid Heat / Rapid Cool on sends heat/cool; turning off cancels."""
    recorded = _attach_relief_client(client)
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    heat_switch = "switch.sleepy_alex_rapid_heat"
    cool_switch = "switch.sleepy_alex_rapid_cool"
    assert hass.states.get(heat_switch) is not None
    assert hass.states.get(cool_switch) is not None
    assert hass.states.get(heat_switch).state == "off"
    assert hass.states.get(cool_switch).state == "off"

    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": heat_switch}, blocking=True
    )
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": heat_switch}, blocking=True
    )
    await hass.services.async_call(
        "switch", "turn_on", {"entity_id": cool_switch}, blocking=True
    )
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": cool_switch}, blocking=True
    )

    assert recorded == [
        ("start", (SERIAL_A, ["zone_a"], 30), {"relief_type": "heat"}),
        ("cancel", (SERIAL_A, ["zone_a"]), {}),
        ("start", (SERIAL_A, ["zone_a"], 30), {"relief_type": "cool"}),
        ("cancel", (SERIAL_A, ["zone_a"]), {}),
    ]


async def test_rapid_heat_and_cool_switches_reflect_active_type(
    hass, patched, client
):
    """When heat relief is active, Rapid Heat is on and Rapid Cool stays off."""
    future_ms = int((time.time() + 1800) * 1000)

    async def live_with_heat(serial: str) -> dict[str, Any]:
        return {
            "serial_number": serial,
            "zones": [
                {
                    "id": "zone_a",
                    "on": True,
                    "temp": 45.0,
                    "thermal_relief": {
                        "type": "heat",
                        "end_time": future_ms,
                        "previous_temp": 24.0,
                        "previous_on": True,
                    },
                },
                {
                    "id": "zone_b",
                    "on": True,
                    "temp": 10.0,
                    "thermal_relief": {
                        "type": "cool",
                        "end_time": future_ms,
                        "previous_temp": 22.0,
                        "previous_on": False,
                    },
                },
            ],
            "status": {"online": True, "sensors": {}},
        }

    client.get_live_device = live_with_heat
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get("switch.sleepy_alex_rapid_heat").state == "on"
    assert hass.states.get("switch.sleepy_alex_rapid_cool").state == "off"
    assert hass.states.get("binary_sensor.sleepy_alex_cooling").state == "on"
    assert (
        hass.states.get("binary_sensor.sleepy_alex_cooling").attributes.get("icon")
        == "mdi:fire"
    )

    # Zone B is cooling: Rapid Cool on, Rapid Heat off.
    zone_b_heat = next(
        s
        for s in hass.states.async_all("switch")
        if s.entity_id.endswith("_rapid_heat") and "alex" not in s.entity_id
    )
    zone_b_cool = next(
        s
        for s in hass.states.async_all("switch")
        if s.entity_id.endswith("_rapid_cool") and "alex" not in s.entity_id
    )
    assert zone_b_heat.state == "off"
    assert zone_b_cool.state == "on"


async def test_thermal_relief_actions_start_and_cancel(hass, patched, client):
    """start_thermal_relief accepts type=heat|cool; cancel_thermal_relief stops it."""
    recorded = _attach_relief_client(client)
    entry = make_entry(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    climate_id = "climate.sleepy_alex_climate"
    await hass.services.async_call(
        DOMAIN,
        "start_thermal_relief",
        {"entity_id": climate_id, "type": "heat", "duration_minutes": 15},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        "cancel_thermal_relief",
        {"entity_id": climate_id},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        "start_thermal_relief",
        {"entity_id": climate_id, "type": "cool", "duration_minutes": 20},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        "start_cooling",
        {"entity_id": climate_id, "duration_minutes": 10},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN,
        "stop_cooling",
        {"entity_id": climate_id},
        blocking=True,
    )

    assert recorded == [
        ("start", (SERIAL_A, ["zone_a"], 15), {"relief_type": "heat"}),
        ("cancel", (SERIAL_A, ["zone_a"]), {}),
        ("start", (SERIAL_A, ["zone_a"], 20), {"relief_type": "cool"}),
        ("start", (SERIAL_A, ["zone_a"], 10), {"relief_type": "cool"}),
        ("cancel", (SERIAL_A, ["zone_a"]), {}),
    ]
