"""Gönderim hızı sınırlayıcıları.

- Kampanya bazlı hız (`Campaign.rate_limit_per_sec`): `Pacer` ile çalışan süreç içinde uygulanır.
- Numara bazlı genel hız (Meta'nın telefon numarası başına throughput sınırı): tüm worker'lar ve
  aynı anda çalışan tüm kampanyalar için Redis'te saniyelik sayaç ile uygulanır.
"""

from __future__ import annotations

import asyncio
import time
from collections import defaultdict
from typing import Protocol


class RateLimiter(Protocol):
    async def acquire(self, key: str, limit_per_sec: int) -> None: ...


class Pacer:
    """Ardışık çağrılar arasında en az 1/rate saniye bırakır (tek kampanya içi)."""

    def __init__(self, rate_per_sec: int, clock=time.monotonic, sleep=asyncio.sleep) -> None:
        self.interval = 1.0 / max(1, rate_per_sec)
        self._next = 0.0
        self._clock, self._sleep = clock, sleep

    async def wait(self) -> None:
        now = self._clock()
        if now < self._next:
            await self._sleep(self._next - now)
            now = self._next
        self._next = now + self.interval


class RedisRateLimiter:
    """Saniyelik sabit pencere: INCR wa:rate:<key>:<epoch_sn>. Sınır aşıldıysa bir sonraki saniyeyi bekler."""

    def __init__(self, redis) -> None:  # redis.asyncio.Redis
        self.redis = redis

    async def acquire(self, key: str, limit_per_sec: int) -> None:
        while True:
            now = time.time()
            window = int(now)
            rkey = f"wa:rate:{key}:{window}"
            count = await self.redis.incr(rkey)
            if count == 1:
                await self.redis.expire(rkey, 2)
            if count <= limit_per_sec:
                return
            await asyncio.sleep(max(0.0, window + 1 - now))


class MemoryRateLimiter:
    """Tek süreç / test için."""

    def __init__(self, clock=time.time, sleep=asyncio.sleep) -> None:
        self.counts: dict[tuple[str, int], int] = defaultdict(int)
        self._clock, self._sleep = clock, sleep
        self.waits = 0

    async def acquire(self, key: str, limit_per_sec: int) -> None:
        while True:
            now = self._clock()
            window = int(now)
            self.counts[(key, window)] += 1
            if self.counts[(key, window)] <= limit_per_sec:
                return
            self.waits += 1
            await self._sleep(max(0.0, window + 1 - now))
