import asyncio
import json
from types import SimpleNamespace

import pytest

from btcintel.engine import FeedStatus
from btcintel.feeds import binance


PONG = {"op": "ping", "success": True, "ret_msg": "pong"}
ACK = {"op": "subscribe", "success": True, "ret_msg": "", "req_id": ""}


class _Socket:
    def __init__(self, state, responses, *, keep_sending_pongs=False):
        self.state = state
        self.responses = iter(responses)
        self.keep_sending_pongs = keep_sending_pongs
        self.sent = []
        self.connected_at_recv = []
        self.closed = asyncio.Event()

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.closed.set()

    async def send(self, raw):
        self.sent.append(json.loads(raw))

    async def recv(self):
        response = next(self.responses, None)
        if response is None and not self.keep_sending_pongs:
            await asyncio.Future()
        self.connected_at_recv.append(self.state.connected)
        await asyncio.sleep(0)
        return json.dumps(response or PONG)


def _mock_feed(monkeypatch, responses, **socket_options):
    state = FeedStatus("bybit_liq")
    socket = _Socket(state, responses, **socket_options)
    monkeypatch.setattr(binance.websockets, "connect", lambda *_args, **_kwargs: socket)
    feeds = object.__new__(binance.BinanceFeeds)
    feeds.e = SimpleNamespace(feed=lambda _name: state)
    feeds.cfg = SimpleNamespace(symbol="BTCUSDT", bybit_ws="wss://stream.bybit.com/v5/public/linear")
    return feeds, state, socket


def test_positive_ack_marks_bybit_connected_without_liquidations(monkeypatch):
    async def run():
        feeds, state, socket = _mock_feed(monkeypatch, [PONG, ACK, PONG])
        task = asyncio.create_task(feeds.bybit_ws())
        try:
            async def wait_for_messages():
                while state.msgs < 2:
                    await asyncio.sleep(0)

            await asyncio.wait_for(wait_for_messages(), timeout=1)
            assert socket.sent == [{"op": "subscribe", "args": ["allLiquidation.BTCUSDT"]}]
            assert socket.connected_at_recv == [False, False, True]
            assert state.connected and state.last_ms > 0
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())


@pytest.mark.parametrize(
    ("response", "expected_error"),
    [
        ({"op": "subscribe", "success": False, "ret_msg": "private upstream text"}, "rechazó"),
        ({"op": "subscribe", "success": "true"}, "rechazó"),
        (PONG, "no confirmó"),
    ],
)
def test_bybit_without_ack_reconnects_and_stays_disconnected(monkeypatch, response, expected_error):
    async def run():
        monkeypatch.setattr(binance, "BYBIT_SUBSCRIBE_TIMEOUT_S", 0.03)
        feeds, state, socket = _mock_feed(monkeypatch, [response], keep_sending_pongs=True)
        task = asyncio.create_task(feeds.bybit_ws())
        try:
            await asyncio.wait_for(socket.closed.wait(), timeout=1)
            assert not state.connected
            assert state.msgs == 0
            assert state.reconnects == 1
            assert expected_error in state.error
            assert "private upstream text" not in state.error
        finally:
            task.cancel()
            await asyncio.gather(task, return_exceptions=True)

    asyncio.run(run())
