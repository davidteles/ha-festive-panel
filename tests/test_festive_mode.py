"""Scenario tests for examples/festive-mode-package.yaml: Auto follows the tree, On and Off are kept."""
from __future__ import annotations

import pytest
import yaml

from homeassistant.core import State
from homeassistant.setup import async_setup_component

from .conftest import REPO

PACKAGE = yaml.safe_load((REPO / "examples/festive-mode-package.yaml").read_text(encoding="utf-8"))
TREE, MODE, ACTIVE = "light.christmas_tree", "input_select.festive_mode", "binary_sensor.festive_mode_active"


async def load(hass, tree: str) -> None:
    hass.states.async_set(TREE, tree)
    for domain, config in PACKAGE.items():
        assert await async_setup_component(hass, domain, {domain: config})
    await hass.async_start()
    await hass.async_block_till_done()


async def test_auto_on_and_off(hass) -> None:
    await load(hass, "on")
    assert hass.states.get(MODE).state == "Auto"
    assert hass.states.get(ACTIVE).state == "on"
    hass.states.async_set(TREE, "off")
    await hass.async_block_till_done()
    assert hass.states.get(ACTIVE).state == "off"
    for option, active in (("On", "on"), ("Off", "off")):
        await hass.services.async_call("input_select", "select_option", {"entity_id": MODE, "option": option}, blocking=True)
        await hass.async_block_till_done()
        assert hass.states.get(ACTIVE).state == active


@pytest.mark.parametrize(("choice", "tree", "active"), [("Off", "on", "off"), ("On", "off", "on"), ("Auto", "on", "on")])
async def test_the_choice_survives_a_restart(hass, before_restart, choice, tree, active) -> None:
    await before_restart(State(MODE, choice))
    await load(hass, tree)
    assert hass.states.get(MODE).state == choice
    assert hass.states.get(ACTIVE).state == active
