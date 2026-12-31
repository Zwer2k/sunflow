"""Only one Sunflow App (stable or Edge) may run at a time."""

import asyncio
from contextlib import suppress
import logging
from types import SimpleNamespace
from typing import Any

import aiohttp
from fastapi import FastAPI
import pytest
from sunflow import integration_link
from sunflow.api import app as app_module
from sunflow.api.app import _watch_peer
from sunflow.integration_link import peer_slug, running_peer


@pytest.mark.parametrize(
    ("own", "peer"),
    [
        ("2b15894e_sunflow", "2b15894e_sunflow_edge"),
        ("2b15894e_sunflow_edge", "2b15894e_sunflow"),
        ("local_sunflow", "local_sunflow_edge"),
        ("2b15894e_other", None),
        ("", None),
    ],
)
def test_peer_slug(own: str, peer: str | None) -> None:
    """The other App of the same repository."""
    assert peer_slug(own) == peer


@pytest.mark.parametrize(
    ("peer_info", "expected"),
    [
        pytest.param({"name": "Sunflow Edge", "state": "started"}, "Sunflow Edge", id="running"),
        pytest.param({"name": "Sunflow Edge", "state": "stopped"}, None, id="stopped"),
        pytest.param(None, None, id="not-installed"),
    ],
)
async def test_running_peer(monkeypatch: pytest.MonkeyPatch, peer_info: dict[str, Any] | None, expected: str | None) -> None:
    """The other App counts only while it is started."""
    infos = {"self": {"slug": "2b15894e_sunflow"}, "2b15894e_sunflow_edge": peer_info}

    async def info(token: str, slug: str) -> dict[str, Any] | None:
        return infos[slug]

    monkeypatch.setattr(integration_link, "_addon_info", info)
    assert await running_peer("token") == expected


class Answer:
    """What the Supervisor answers to a request for an App's info."""

    def __init__(self, status: int, data: dict[str, Any] | None = None) -> None:
        self.status = status
        self.data = data

    async def __aenter__(self) -> "Answer":
        return self

    async def __aexit__(self, *_: Any) -> None:
        return None

    async def json(self) -> dict[str, Any]:
        return {"data": self.data}

    def raise_for_status(self) -> None:
        raise aiohttp.ClientError(f"status {self.status}")


@pytest.mark.parametrize(
    ("status", "expected"),
    [pytest.param(200, {"state": "started"}, id="installed"), pytest.param(404, None, id="not installed")],
)
async def test_info_of_an_app(monkeypatch: pytest.MonkeyPatch, status: int, expected: dict[str, Any] | None) -> None:
    monkeypatch.setattr(aiohttp.ClientSession, "get", lambda *_, **__: Answer(status, {"state": "started"}))

    assert await integration_link._addon_info("token", "2b15894e_sunflow_edge") == expected


async def test_halt_stays_while_the_supervisor_does_not_answer(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture,
) -> None:
    """Its restart tells nothing about the other App, which goes on controlling the same devices; logged once."""
    caplog.set_level(logging.WARNING)
    asked: list[str] = []

    def restarting(*args: Any, **_: Any) -> Answer:
        asked.append(str(args[-1]))
        return Answer(502)

    monkeypatch.setattr(aiohttp.ClientSession, "get", restarting)
    monkeypatch.setattr(app_module, "PEER_CHECK_SECONDS", 0.01)
    beside = FastAPI()
    beside.state.controller, beside.state.integration_token = SimpleNamespace(blocked="Sunflow Edge"), "token"

    with suppress(TimeoutError):
        await asyncio.wait_for(_watch_peer(beside, "token", 8099), 0.3)

    assert beside.state.controller.blocked == "Sunflow Edge"
    assert len(asked) > 2
    assert sum("another Sunflow App failed" in r.message for r in caplog.records) == 1
