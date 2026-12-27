"""Run the real blueprint file in a test Home Assistant.

The tree and the people are plain states the test sets; "turn on" and "turn off" only change
the fake tree. The clock starts at noon on 10 December 2026 in Lisbon (sunset is about 17:15).
"""
from __future__ import annotations

import asyncio
import shutil
from datetime import datetime, timedelta
from pathlib import Path

import pytest
from pytest_homeassistant_custom_component.common import async_fire_time_changed

from homeassistant.core import HomeAssistant, ServiceCall, State
from homeassistant.helpers import restore_state
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

REPO = Path(__file__).resolve().parent.parent
TREE = "light.tree"


@pytest.fixture
def expected_lingering_timers() -> bool:
    """Tests end with the automation still waiting for its next time; that's expected here."""
    return True


@pytest.fixture
def hass_config_dir(hass_tmp_config_dir: str) -> str:
    """Each test gets its own config folder, so tests can run side by side (pytest -n 4)."""
    return hass_tmp_config_dir


@pytest.fixture(autouse=True)
async def lisbon(hass: HomeAssistant, freezer) -> None:
    hass.config.latitude, hass.config.longitude, hass.config.elevation = 38.7, -9.1, 0
    await hass.config.async_set_time_zone("Europe/Lisbon")
    freezer.move_to("2026-12-10 12:00:00+00:00")


@pytest.fixture
def before_restart(hass: HomeAssistant, hass_storage):
    """What Home Assistant remembers from before a restart, loaded from its storage like the real thing."""
    async def _load(*states: State) -> None:
        now = dt_util.utcnow().isoformat()
        hass_storage[restore_state.STORAGE_KEY] = {
            "version": restore_state.STORAGE_VERSION, "key": restore_state.STORAGE_KEY,
            "data": [{"state": {"entity_id": s.entity_id, "state": s.state, "attributes": dict(s.attributes),
                                "last_changed": now, "last_updated": now}, "last_seen": now} for s in states],
        }
        await restore_state.async_load(hass)
    return _load


async def settle(hass: HomeAssistant, rounds: int = 30) -> None:
    for _ in range(rounds):
        await asyncio.sleep(0)


@pytest.fixture
def at(hass: HomeAssistant, freezer):
    """Move the clock to a local time ("23:59", or "01:00" = the next day when it is already past)."""
    async def _at(clock: str) -> None:
        await settle(hass)
        hour, minute, *second = (int(part) for part in clock.split(":"))
        target = dt_util.now().replace(hour=hour, minute=minute, second=second[0] if second else 0, microsecond=0)
        if target <= dt_util.now():
            target += timedelta(days=1)
        while (now := dt_util.now()) < target:  # to every full five minutes, so that timers in between fire on time
            step = now.replace(minute=now.minute // 5 * 5, second=0, microsecond=0) + timedelta(minutes=5)
            freezer.move_to(min(target, step).astimezone(dt_util.UTC))
            async_fire_time_changed(hass, dt_util.utcnow(), fire_all=False)
            await settle(hass)
    return _at


@pytest.fixture
def switched(hass: HomeAssistant) -> list[str]:
    """Every time the blueprint switches the tree: "on 17:00"."""
    calls: list[str] = []

    def handler(state: str):
        async def _handle(call: ServiceCall) -> None:
            assert call.data["entity_id"] == [TREE]
            calls.append(f"{state} {dt_util.now():%H:%M}")
            hass.states.async_set(TREE, state)
        return _handle

    hass.services.async_register("homeassistant", "turn_on", handler("on"))
    hass.services.async_register("homeassistant", "turn_off", handler("off"))
    return calls


@pytest.fixture
def home(hass: HomeAssistant):
    """Who is home: home(1), home(0). Alex is the person whose arrivals count."""
    def _home(count: int, alex: str | None = None) -> None:
        hass.states.async_set("person.alex", alex or ("home" if count else "not_home"))
        hass.states.async_set("zone.home", str(count))
    return _home


@pytest.fixture
async def tree_schedule(hass: HomeAssistant, switched, home):
    """Load the blueprint; the tree is plugged in and off, one person is home unless said otherwise."""
    async def _load(tree: str = "off", people_home: int = 1, start: bool = False, last_run: datetime | None = None, **inputs) -> None:
        hass.states.async_set(TREE, tree)
        home(people_home)
        assert await async_setup_component(hass, "sun", {})
        target = Path(hass.config.path("blueprints/automation/test/festive_tree_schedule.yaml"))
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy(REPO / "blueprints/automation/festive_tree_schedule.yaml", target)
        assert await async_setup_component(hass, "automation", {"automation": [{
            "alias": "tree", "id": "tree",
            "use_blueprint": {"path": "test/festive_tree_schedule.yaml", "input": {"tree": TREE, "people": ["person.alex"], **inputs}},
        }]})
        await settle(hass)
        assert hass.states.get("automation.tree").state == "on"
        if start:
            await hass.async_start()
        await settle(hass)
    return _load
