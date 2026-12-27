"""Scenario tests for the tree schedule blueprint: a normal day, late nights, guests, and
what happens when Home Assistant or the tree was offline at the wrong moment."""
from __future__ import annotations

import pytest

from homeassistant.core import CoreState, State

from .conftest import TREE


@pytest.fixture
def last_ran(before_restart):
    """The automation's last run before the restart."""
    async def _last_ran(when: str) -> None:
        await before_restart(State("automation.tree", "on", {"last_triggered": when}))
    return _last_ran


# ---------------------------------------------------------------- a normal day

async def test_a_normal_day(tree_schedule, switched, at) -> None:
    await tree_schedule()
    await at("23:59")
    assert len(switched) == 1 and "on 16:50" < switched[0] < "on 17:10", switched  # 15 min before sunset
    await at("12:00")
    assert switched[1:] == ["off 00:00"]


async def test_nobody_home_stays_dark_until_someone_arrives(tree_schedule, switched, home, at) -> None:
    await tree_schedule(people_home=0)
    await at("20:00")
    assert switched == []
    home(1)
    await at("20:05")
    assert switched == ["on 20:00"]


async def test_arriving_in_the_afternoon_does_nothing(tree_schedule, switched, home, at) -> None:
    await tree_schedule(people_home=0)
    await at("15:00")
    home(1)
    await at("16:00")
    assert switched == []


async def test_everyone_leaves(tree_schedule, switched, home, at) -> None:
    await tree_schedule()
    await at("20:00")
    home(0)
    await at("20:05")
    assert [s.split()[0] for s in switched] == ["on", "off"]


async def test_a_guest_keeps_it_on(hass, tree_schedule, switched, home, at) -> None:
    hass.states.async_set("input_boolean.guest", "on")
    await tree_schedule(people_home=0, guest_switch="input_boolean.guest")
    await at("20:00")
    assert [s.split()[0] for s in switched] == ["on"]
    home(1)
    home(0)
    await at("20:30")
    assert len(switched) == 1


@pytest.mark.parametrize("off_time", ["00:00:00", "22:30:00", "01:00:00"])
async def test_late_nights_stay_on(tree_schedule, switched, at, off_time) -> None:
    await tree_schedule(off_time=off_time, late_nights="12-10, 12-31")
    await at("11:00")
    assert [s.split()[0] for s in switched] == ["on"]
    await at("12:00")
    await at("11:00")  # the night after is a normal one
    assert switched[-1].startswith("off")


async def test_an_unplugged_tree_is_left_alone(hass, tree_schedule, switched, at) -> None:
    await tree_schedule(tree="unavailable")
    await at("11:00")
    assert switched == []


# ---------------------------------------------------------------- the switch-off time

async def test_arriving_in_the_evening_with_a_switch_off_time_after_midnight(tree_schedule, switched, home, at) -> None:
    await tree_schedule(people_home=0, off_time="01:00:00")
    await at("21:00")
    home(1)
    await at("23:00")
    assert switched == ["on 21:00"]
    await at("02:00")
    assert switched == ["on 21:00", "off 01:00"]


async def test_arriving_after_the_switch_off_time(tree_schedule, switched, home, at) -> None:
    await tree_schedule(people_home=0, off_time="22:00:00")
    await at("22:30")
    home(1)
    await at("23:30")
    assert switched == []


# ---------------------------------------------------------------- phones that drop out

async def test_a_phone_that_drops_out_for_a_moment(tree_schedule, switched, home, at) -> None:
    """The phone app reloading looks like leaving and arriving."""
    await tree_schedule()
    await at("20:00")
    home(0, "unknown")
    await at("20:00:30")
    home(1)
    await at("20:30")
    assert [s.split()[0] for s in switched] == ["on"]


async def test_switched_off_by_hand_stays_off_when_a_phone_comes_back(hass, tree_schedule, switched, home, at) -> None:
    await tree_schedule()
    await at("20:00")
    hass.states.async_set(TREE, "off")
    home(1, "unavailable")
    await at("20:10")
    home(1)
    await at("23:00")
    assert len(switched) == 1


# ---------------------------------------------------------------- offline at the wrong moment

async def test_the_tree_was_offline_at_sunset(hass, tree_schedule, switched, at) -> None:
    await tree_schedule()
    await at("16:30")
    hass.states.async_set(TREE, "unavailable")
    await at("18:00")
    hass.states.async_set(TREE, "off")
    await at("18:05")
    assert switched == ["on 18:00"]


async def test_the_tree_was_offline_at_the_switch_off_time(hass, tree_schedule, switched, at) -> None:
    await tree_schedule()
    await at("23:55")
    hass.states.async_set(TREE, "unavailable")
    await at("00:20")
    hass.states.async_set(TREE, "on")
    await at("00:25")
    assert switched[1:] == ["off 00:20"]


async def test_a_dropout_does_not_undo_what_you_did(hass, tree_schedule, switched, at) -> None:
    """Off by hand in the evening, on by hand in the morning: a tree that drops out for a minute stays so."""
    await tree_schedule()
    await at("20:00")
    hass.states.async_set(TREE, "off")
    for clock in ("20:30", "22:00"):
        await at(clock)
        hass.states.async_set(TREE, "unavailable")
        await at(clock + ":40")
        hass.states.async_set(TREE, "off")
    await at("09:00")
    assert len(switched) == 1
    hass.states.async_set(TREE, "on")
    await at("10:00")
    hass.states.async_set(TREE, "unavailable")
    await at("10:01")
    hass.states.async_set(TREE, "on")
    await at("10:30")
    assert len(switched) == 1


async def test_plugged_in_during_the_day_is_not_switched_off(hass, tree_schedule, switched, at) -> None:
    await tree_schedule(tree="unavailable")
    await at("10:00")
    hass.states.async_set(TREE, "on")
    await at("11:00")
    assert switched == []


async def test_home_assistant_was_off_at_sunset(hass, last_ran, tree_schedule, switched, at, freezer) -> None:
    hass.set_state(CoreState.not_running)
    await last_ran("2026-12-10T00:00:00+00:00")
    freezer.move_to("2026-12-10 18:30:00+00:00")
    await tree_schedule(start=True)
    assert switched == ["on 18:30"]


async def test_home_assistant_restarts_in_the_evening(hass, last_ran, tree_schedule, switched, at, freezer) -> None:
    """The evening start did run: a tree switched off by hand stays off."""
    hass.set_state(CoreState.not_running)
    await last_ran("2026-12-10T17:00:10+00:00")
    freezer.move_to("2026-12-10 18:30:00+00:00")
    await tree_schedule(start=True)
    await at("23:00")
    assert switched == []


@pytest.mark.parametrize(("late_nights", "expected"), [("12-24", ["off 00:04"]), ("12-10", [])])
async def test_home_assistant_was_off_at_midnight(hass, last_ran, tree_schedule, switched, at, freezer, late_nights, expected) -> None:
    hass.set_state(CoreState.not_running)
    await last_ran("2026-12-10T17:00:10+00:00")
    freezer.move_to("2026-12-11 00:04:00+00:00")
    await tree_schedule(tree="on", start=True, late_nights=late_nights)
    await at("11:00")
    assert switched == expected


async def test_nobody_home_after_the_restart_stays_dark(hass, tree_schedule, switched, at, freezer) -> None:
    hass.set_state(CoreState.not_running)
    freezer.move_to("2026-12-10 18:30:00+00:00")
    await tree_schedule(people_home=0, start=True)
    await at("23:00")
    assert switched == []


@pytest.mark.parametrize("offset", ["-01:00:00", {"hours": -1, "minutes": 0, "seconds": 0}, "00:30:00"])
async def test_the_offset_as_text_or_from_the_editor(hass, tree_schedule, switched, at, offset) -> None:
    await tree_schedule(sunset_offset=offset)
    await at("16:00")
    hass.states.async_set(TREE, "unavailable")
    await at("19:00")
    hass.states.async_set(TREE, "off")
    await at("19:05")
    assert switched == ["on 19:00"]
