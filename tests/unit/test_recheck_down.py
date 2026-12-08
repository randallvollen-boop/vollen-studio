"""A service that is down is asked again, so a restart heals by itself."""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from studio_mac import app as app_module
from studio_mac.models import ConnectorState


class _Registry:
    def __init__(self, state: ConnectorState) -> None:
        self.state = state
        self.replaced: list[str] = []

    def spec(self, connector_id: str):
        return SimpleNamespace(health=self.state)

    def replace_spec(self, connector_id: str, spec) -> None:
        self.replaced.append(connector_id)
        self.state = spec.health


class _Connector:
    def __init__(self) -> None:
        self.probes = 0

    def spec(self):
        return SimpleNamespace(id="pictures_elsewhere")

    async def probe(self):
        self.probes += 1
        return SimpleNamespace(id="pictures_elsewhere", health=ConnectorState.ACTIVE)


@pytest.mark.parametrize(("state", "probes"), [(ConnectorState.DOWN, 1), (ConnectorState.ACTIVE, 0)])
def test_only_a_down_service_is_asked_again(monkeypatch, state, probes) -> None:
    monkeypatch.setattr(app_module, "RECHECK_DOWN_S", 0.01)
    monkeypatch.setattr(app_module, "ConnectorSpec", SimpleNamespace)
    registry, connector = _Registry(state), _Connector()

    async def run() -> None:
        task = asyncio.create_task(app_module.recheck_down_services(registry, [connector]))
        await asyncio.sleep(0.05)
        task.cancel()

    asyncio.run(run())
    assert min(connector.probes, 1) == probes
    assert registry.state is ConnectorState.ACTIVE
