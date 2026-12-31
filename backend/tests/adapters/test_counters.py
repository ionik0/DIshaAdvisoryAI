"""Counters: the Redis adapter (stand-in client, and the real client against a closed port) and
the in-memory fake. No Redis server is used."""

import pytest
from redis.exceptions import ConnectionError as RedisConnectionError

from app.adapters.fake.counters import FakeCounters
from app.adapters.redis import counters as redis_module
from app.adapters.redis.counters import RedisCounters
from app.core.ports import CountersUnavailableError

pytestmark = pytest.mark.anyio


class _Pipe:
    def __init__(self, client):
        self.client = client
        self.queued = []

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc_info):
        return None

    def incr(self, key):
        self.queued.append(("incr", key))

    def incrby(self, key, delta):
        self.queued.append(("incrby", key, delta))

    def expire(self, key, seconds, nx=False):
        self.queued.append(("expire", key, seconds, nx))

    async def execute(self):
        if self.client.broken:
            raise RedisConnectionError("down")
        self.client.calls.extend(self.queued)
        if self.queued[0][0] == "incrby":
            for command in self.queued:
                if command[0] == "incrby":
                    _, key, delta = command
                    self.client.values[key] = self.client.values.get(key, 0) + delta
            return []
        self.client.values[self.queued[0][1]] = self.client.values.get(self.queued[0][1], 0) + 1
        return [self.client.values[self.queued[0][1]], True]


class _Client:
    def __init__(self, broken=False):
        self.values = {}
        self.calls = []
        self.broken = broken
        self.closed = False

    def pipeline(self, transaction=True):
        return _Pipe(self)

    def _check(self):
        if self.broken:
            raise RedisConnectionError("down")

    async def decr(self, key):
        self._check()
        self.values[key] = self.values.get(key, 0) - 1
        return self.values[key]

    async def set(self, key, value, keepttl=False):
        self.calls.append(("set", key, value, keepttl))
        self.values[key] = value

    async def get(self, key):
        self._check()
        value = self.values.get(key)
        return None if value is None else str(value)

    async def mget(self, keys):
        return [await self.get(key) for key in keys]

    async def ping(self):
        self._check()
        return True

    async def aclose(self):
        self.closed = True


def _counters(monkeypatch, client):
    seen = {}

    def fake_from_url(url, **options):
        seen.update(url=url, **options)
        return client

    monkeypatch.setattr(redis_module.redis_client, "from_url", fake_from_url)
    return RedisCounters("redis://localhost:6379/0"), seen


async def test_monitoring_batch_and_expiry(monkeypatch):
    client = _Client()
    counters, _ = _counters(monkeypatch, client)
    await counters.increment_metrics({"answered": 1, "tokens": 400}, 604800)
    await counters.increment_metrics({"answered": 1, "tokens": 300}, 604800)
    assert await counters.read_metrics(["tokens", "missing", "answered"]) == [700, 0, 2]
    assert ("expire", "tokens", 604800, True) in client.calls
    client.broken = True
    with pytest.raises(CountersUnavailableError):
        await counters.read_metrics(["tokens"])
    with pytest.raises(CountersUnavailableError):
        await counters.increment_metrics({"answered": 1}, 10)


async def test_client_has_short_time_limits(monkeypatch):
    _, seen = _counters(monkeypatch, _Client())
    assert seen["socket_timeout"] == 1.0 and seen["socket_connect_timeout"] == 1.0


async def test_add_one_sets_expiry_only_once_in_one_round_trip(monkeypatch):
    client = _Client()
    counters, _ = _counters(monkeypatch, client)
    assert await counters.add_one("k", 60) == 1
    assert await counters.add_one("k", 60) == 2
    assert ("expire", "k", 60, True) in client.calls  # nx=True: the first expiry stays


async def test_take_one_back_never_goes_below_zero(monkeypatch):
    client = _Client()
    counters, _ = _counters(monkeypatch, client)
    await counters.take_one_back("gone")
    assert client.values["gone"] == 0
    assert ("set", "gone", 0, True) in client.calls


async def test_get_and_ping_and_close(monkeypatch):
    client = _Client()
    counters, _ = _counters(monkeypatch, client)
    assert await counters.get("missing") == 0
    await counters.add_one("k", 60)
    assert await counters.get("k") == 1
    await counters.ping()
    await counters.close()
    assert client.closed


@pytest.mark.parametrize("method", ["add_one", "take_one_back", "get", "ping"])
async def test_redis_errors_become_unavailable(monkeypatch, method):
    counters, _ = _counters(monkeypatch, _Client(broken=True))
    args = ("k", 60) if method == "add_one" else ("k",) if method != "ping" else ()
    with pytest.raises(CountersUnavailableError):
        await getattr(counters, method)(*args)


async def test_real_client_against_a_closed_port_is_unavailable():
    counters = RedisCounters("redis://127.0.0.1:1/0")
    try:
        with pytest.raises(CountersUnavailableError):
            await counters.ping()
    finally:
        await counters.close()


async def test_fake_counters():
    fake = FakeCounters()
    assert await fake.add_one("k", 60) == 1
    await fake.take_one_back("k")
    await fake.take_one_back("k")
    assert await fake.get("k") == 0
    await fake.ping()
    await fake.close()
    assert fake.closed
    with pytest.raises(CountersUnavailableError):
        await FakeCounters(available=False).add_one("k", 60)
