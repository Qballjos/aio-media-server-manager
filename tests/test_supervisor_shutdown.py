"""Appliance shutdown: reverse-order stop, then main() is released."""

import asyncio
import signal

import pytest

from core.supervisor import ProcessEntry, ProcessSpec, ProcessState, ProcessSupervisor


@pytest.mark.asyncio
async def test_shutdown_stops_in_reverse_order_and_releases_main(monkeypatch):
    # Fresh instance: shutdown leaves the supervisor permanently shutting down.
    monkeypatch.setattr(ProcessSupervisor, "_instance", None)
    supervisor = ProcessSupervisor()
    names = ["first", "second", "third"]
    supervisor._start_order = list(names)
    supervisor._entries = {
        name: ProcessEntry(
            spec=ProcessSpec(name=name, cmd=[name]), state=ProcessState.RUNNING
        )
        for name in names
    }
    stopped: list[str] = []

    async def fake_stop(entry):
        stopped.append(entry.spec.name)

    monkeypatch.setattr(supervisor, "_do_stop", fake_stop)
    waiter = asyncio.create_task(supervisor.wait_until_stopped())

    await supervisor._shutdown(signal.SIGTERM)
    await asyncio.wait_for(waiter, timeout=1)

    assert stopped == ["third", "second", "first"]
