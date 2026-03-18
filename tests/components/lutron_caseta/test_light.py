"""Tests for the Lutron Caseta integration."""

from typing import Any
from unittest.mock import AsyncMock

import pytest

from homeassistant.components.light import ATTR_BRIGHTNESS, DOMAIN as LIGHT_DOMAIN
from homeassistant.components.lutron_caseta.light import (
    LutronCasetaLightExtraStoredData,
    to_hass_level,
)
from homeassistant.const import SERVICE_TURN_ON, STATE_OFF, STATE_ON
from homeassistant.core import HomeAssistant, State
from homeassistant.helpers import entity_registry as er

from tests.common import mock_restore_cache_with_extra_data

from . import MockBridge, async_setup_integration

KITCHEN_LIGHT_ENTITY_ID = "light.kitchen_main_lights"
KITCHEN_LIGHT_DEVICE_ID = "901"


@pytest.fixture
async def mock_bridge(hass: HomeAssistant) -> MockBridge:
    """Set up a mock bridge instance for light tests."""
    instance = MockBridge()

    def factory(*args: Any, **kwargs: Any) -> MockBridge:
        return instance

    instance.set_value = AsyncMock(side_effect=instance.set_value)
    await async_setup_integration(hass, factory)
    await hass.async_block_till_done()
    return instance


async def test_light_unique_id(
    hass: HomeAssistant, entity_registry: er.EntityRegistry
) -> None:
    """Test a light unique id."""
    await async_setup_integration(hass, MockBridge)

    ra3_entity_id = "light.basement_bedroom_main_lights"
    caseta_entity_id = "light.kitchen_main_lights"

    # Assert that RA3 lights will have the bridge serial hash and the zone id as the uniqueID
    assert entity_registry.async_get(ra3_entity_id).unique_id == "000004d2_801"

    # Assert that Caseta lights will have the serial number as the uniqueID
    assert entity_registry.async_get(caseta_entity_id).unique_id == "5442321"

    state = hass.states.get(ra3_entity_id)
    assert state.state == STATE_ON


async def test_turn_on_without_brightness_uses_last_brightness(
    hass: HomeAssistant, mock_bridge: MockBridge
) -> None:
    """Test that turn_on without brightness uses the last known brightness."""
    # Simulate bridge reporting a dimmed level (e.g. physical slider at ~50%)
    mock_bridge.devices[KITCHEN_LIGHT_DEVICE_ID]["current_state"] = 50
    mock_bridge.call_subscribers(KITCHEN_LIGHT_DEVICE_ID)
    await hass.async_block_till_done()

    # Turn the light off
    mock_bridge.devices[KITCHEN_LIGHT_DEVICE_ID]["current_state"] = 0
    mock_bridge.call_subscribers(KITCHEN_LIGHT_DEVICE_ID)
    await hass.async_block_till_done()

    assert hass.states.get(KITCHEN_LIGHT_ENTITY_ID).state == STATE_OFF

    # Turn on without specifying brightness — should restore to last known level
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {"entity_id": KITCHEN_LIGHT_ENTITY_ID},
        blocking=True,
    )
    await hass.async_block_till_done()

    # Bridge should have been called with the last known Lutron level (50)
    mock_bridge.set_value.assert_called_once()
    call_kwargs = mock_bridge.set_value.call_args
    assert call_kwargs.args[0] == KITCHEN_LIGHT_DEVICE_ID
    assert call_kwargs.kwargs["value"] == 50


async def test_turn_on_without_brightness_defaults_to_full_when_no_history(
    hass: HomeAssistant,
) -> None:
    """Test that turn_on without brightness defaults to 100% when no prior level exists."""
    instance = MockBridge()
    instance.set_value = AsyncMock(side_effect=instance.set_value)

    # Start the light off so no brightness is seeded from current state
    instance.devices[KITCHEN_LIGHT_DEVICE_ID]["current_state"] = 0

    def factory(*args: Any, **kwargs: Any) -> MockBridge:
        return instance

    await async_setup_integration(hass, factory)
    await hass.async_block_till_done()

    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {"entity_id": KITCHEN_LIGHT_ENTITY_ID},
        blocking=True,
    )
    await hass.async_block_till_done()

    # Should default to 100 (full brightness in Lutron scale)
    instance.set_value.assert_called_once()
    call_kwargs = instance.set_value.call_args
    assert call_kwargs.args[0] == KITCHEN_LIGHT_DEVICE_ID
    assert call_kwargs.kwargs["value"] == 100


async def test_last_brightness_restored_from_extra_data(
    hass: HomeAssistant,
) -> None:
    """Test that last brightness is restored from ExtraStoredData across restarts."""
    # Seed the restore cache with a stored last_brightness equivalent to Lutron level 60
    stored_brightness = to_hass_level(60)
    mock_restore_cache_with_extra_data(
        hass,
        [
            (
                State(KITCHEN_LIGHT_ENTITY_ID, STATE_OFF),
                LutronCasetaLightExtraStoredData(
                    last_brightness=stored_brightness
                ).as_dict(),
            )
        ],
    )

    instance = MockBridge()
    instance.set_value = AsyncMock(side_effect=instance.set_value)
    instance.devices[KITCHEN_LIGHT_DEVICE_ID]["current_state"] = 0

    def factory(*args: Any, **kwargs: Any) -> MockBridge:
        return instance

    await async_setup_integration(hass, factory)
    await hass.async_block_till_done()

    # Turn on — should use restored brightness
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {"entity_id": KITCHEN_LIGHT_ENTITY_ID},
        blocking=True,
    )
    await hass.async_block_till_done()

    instance.set_value.assert_called_once()
    call_kwargs = instance.set_value.call_args
    assert call_kwargs.args[0] == KITCHEN_LIGHT_DEVICE_ID
    assert call_kwargs.kwargs["value"] == 60


async def test_turn_on_with_explicit_brightness_ignores_last_brightness(
    hass: HomeAssistant, mock_bridge: MockBridge
) -> None:
    """Test that an explicit brightness in turn_on overrides last brightness."""
    # Set last known brightness to 50
    mock_bridge.devices[KITCHEN_LIGHT_DEVICE_ID]["current_state"] = 50
    mock_bridge.call_subscribers(KITCHEN_LIGHT_DEVICE_ID)
    await hass.async_block_till_done()

    mock_bridge.devices[KITCHEN_LIGHT_DEVICE_ID]["current_state"] = 0
    mock_bridge.call_subscribers(KITCHEN_LIGHT_DEVICE_ID)
    await hass.async_block_till_done()

    # Turn on with explicit brightness of 255 (100% = Lutron 100)
    await hass.services.async_call(
        LIGHT_DOMAIN,
        SERVICE_TURN_ON,
        {"entity_id": KITCHEN_LIGHT_ENTITY_ID, ATTR_BRIGHTNESS: 255},
        blocking=True,
    )
    await hass.async_block_till_done()

    mock_bridge.set_value.assert_called_once()
    call_kwargs = mock_bridge.set_value.call_args
    assert call_kwargs.args[0] == KITCHEN_LIGHT_DEVICE_ID
    assert call_kwargs.kwargs["value"] == 100
