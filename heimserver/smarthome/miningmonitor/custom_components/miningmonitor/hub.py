"""Fragt die Miner (AxeOS-API) und den Pool (public-pool-API) ab und wertet aus."""

from __future__ import annotations

import asyncio
import logging
import math
import statistics as stats
import time
from collections import deque
from collections.abc import Callable
from datetime import datetime, timedelta
from typing import Any
from urllib.parse import urlparse

import aiohttp

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.event import async_track_time_interval
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    CONF_ADDRESS,
    CONF_HOST,
    CONF_POOL_API,
    CONF_PRICE,
    DEFAULT_POOL_API,
    DEFAULT_PRICE,
    DIFFICULTY_FALLBACK,
    DOMAIN,
    ERROR_MAX,
    HASHRATE_LOW,
    MINER_INTERVAL,
    OFFLINE_AFTER,
    POOL_INTERVAL,
    POOL_STALE,
    REJECT_MAX,
    SUBENTRY_TYPE,
    TEMP_ASIC_MAX,
    TEMP_VR_MAX,
    TWO_32,
)

_LOGGER = logging.getLogger(__name__)

SUFFIX = {"k": 1e3, "K": 1e3, "M": 1e6, "G": 1e9, "T": 1e12, "P": 1e15, "E": 1e18}
YEAR = 365.25 * 86400
MAX_GAP = 300


def parse_diff(value: Any) -> float | None:
    """'4.29G', '123.45M', 4290000000 oder '1234.00' in eine Zahl umwandeln."""
    if value is None:
        return None
    if isinstance(value, (int, float)):
        return float(value)
    text = str(value).strip().replace(",", ".")
    if not text:
        return None
    factor = SUFFIX.get(text[-1], 1.0)
    if text[-1] in SUFFIX:
        text = text[:-1]
    try:
        return float(text) * factor
    except ValueError:
        return None


def _num(info: dict[str, Any] | None, key: str) -> float | None:
    if not info:
        return None
    value = info.get(key)
    if isinstance(value, bool) or value is None:
        return None
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


class Miner:
    def __init__(self, sid: str, name: str, host: str) -> None:
        self.sid = sid
        self.name = name
        self.host = host.strip().removeprefix("http://").removeprefix("https://").split("/")[0]
        self.info: dict[str, Any] | None = None
        self.last_ok: float | None = None
        self.samples: deque[float] = deque(maxlen=288)   # 24 h, alle 5 min
        self.last_sample: float = 0.0
        self.reboot_at: float | None = None
        self.last_uptime: float | None = None

    @property
    def online(self) -> bool:
        return self.last_ok is not None and time.time() - self.last_ok < OFFLINE_AFTER

    @property
    def hashrate_ghs(self) -> float | None:
        if not self.online:
            return 0.0 if self.last_ok is not None else None
        return _num(self.info, "hashRate")

    @property
    def power(self) -> float | None:
        if not self.online:
            return 0.0 if self.last_ok is not None else None
        return _num(self.info, "power")

    def reference_ghs(self) -> float | None:
        expected = _num(self.info, "expectedHashrate")
        if expected:
            return expected
        if len(self.samples) >= 6:
            return stats.median(self.samples)
        return None

    def worker_name(self) -> str | None:
        user = str((self.info or {}).get("stratumUser") or "")
        return user.split(".", 1)[1] if "." in user else None


class Hub:
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.hass = hass
        opts = entry.options
        self.pool_api: str = (opts.get(CONF_POOL_API) or DEFAULT_POOL_API).rstrip("/")
        self.address: str = (opts.get(CONF_ADDRESS) or "").strip()
        self.price: float = float(opts.get(CONF_PRICE, DEFAULT_PRICE) or 0)
        self.miners: dict[str, Miner] = {
            sid: Miner(sid, sub.title, sub.data[CONF_HOST])
            for sid, sub in entry.subentries.items()
            if sub.subentry_type == SUBENTRY_TYPE
        }
        self.pool_client: dict[str, Any] | None = None
        self.pool_network: dict[str, Any] | None = None
        self.pool_ok: float | None = None
        self.pool_error: str | None = None
        self.fallback_difficulty: float | None = None
        self._session = async_get_clientsession(hass)
        self._store: Store[dict[str, Any]] = Store(hass, 1, f"{DOMAIN}.{entry.entry_id}")
        self.data: dict[str, Any] = {}
        self._listeners: list[Callable[[], None]] = []
        self._unsubs: list[Callable[[], None]] = []

    # --------------------------------------------------------------- Ablauf

    async def async_load(self) -> None:
        stored = await self._store.async_load() or {}
        now = dt_util.now()
        self.data = {
            "day": stored.get("day") or now.date().isoformat(),
            "month": stored.get("month") or now.strftime("%Y-%m"),
            "energy": stored.get("energy") or {},
            "best": float(stored.get("best") or 0.0),
            "blocks": stored.get("blocks") or [],
            "block_counts": stored.get("block_counts") or {},
        }
        for sid in self.miners:
            self.data["energy"].setdefault(sid, {"day": 0.0, "month": 0.0, "yesterday": None})

    @callback
    def async_start(self) -> None:
        self._unsubs.append(
            async_track_time_interval(self.hass, self._poll_miners, timedelta(seconds=MINER_INTERVAL))
        )
        self._unsubs.append(
            async_track_time_interval(self.hass, self._poll_pool, timedelta(seconds=POOL_INTERVAL))
        )
        self.hass.async_create_task(self._poll_miners(None))
        self.hass.async_create_task(self._poll_pool(None))

    async def async_stop(self) -> None:
        for unsub in self._unsubs:
            unsub()
        self._unsubs.clear()
        await self._store.async_save(self.data)

    @callback
    def add_listener(self, update: Callable[[], None]) -> Callable[[], None]:
        self._listeners.append(update)
        return lambda: self._listeners.remove(update)

    @callback
    def _notify(self) -> None:
        for update in list(self._listeners):
            update()

    async def _get_json(self, url: str) -> Any:
        async with self._session.get(url, timeout=aiohttp.ClientTimeout(total=15)) as resp:
            resp.raise_for_status()
            return await resp.json(content_type=None)

    # --------------------------------------------------------------- Miner

    async def _poll_miners(self, _now: datetime | None) -> None:
        await asyncio.gather(*(self._poll_miner(m) for m in self.miners.values()))
        self._rollover()
        self._notify()
        self._store.async_delay_save(lambda: self.data, 60)

    async def _poll_miner(self, miner: Miner) -> None:
        now = time.time()
        before_ok, before_power = miner.last_ok, miner.power
        try:
            info = await self._get_json(f"http://{miner.host}/api/system/info")
        except Exception as err:  # noqa: BLE001 – jeder Fehler heißt: nicht erreichbar
            _LOGGER.debug("Miner %s nicht erreichbar: %s", miner.name, err)
            return
        if not isinstance(info, dict):
            return
        uptime = _num(info, "uptimeSeconds")
        if uptime is not None and miner.last_uptime is not None and uptime + 60 < miner.last_uptime:
            miner.reboot_at = now - uptime
        miner.last_uptime = uptime
        miner.info = info
        miner.last_ok = now
        # Energie: letzte Leistung über die Zeit seit der letzten Antwort
        if before_ok is not None and before_power is not None and 0 < now - before_ok <= MAX_GAP:
            kwh = before_power * (now - before_ok) / 3_600_000
            energy = self.data["energy"][miner.sid]
            energy["day"] += kwh
            energy["month"] += kwh
        ghs = _num(info, "hashRate")
        if ghs and now - miner.last_sample >= 300 and (uptime or 0) > 600:
            miner.samples.append(ghs)
            miner.last_sample = now
        for key in ("bestDiff",):
            best = parse_diff(info.get(key))
            if best and best > self.data["best"]:
                self.data["best"] = best
        # Bitaxe/AxeOS: blockFound (bleibt gesetzt, bis er bestätigt wird)
        if info.get("blockFound") and not any(b.get("miner") == miner.name for b in self.data["blocks"][-1:]):
            self.data["blocks"].append({"miner": miner.name, "zeit": dt_util.now().isoformat()})
        # NerdQAxe: Zähler gefundener Blöcke
        total = _num(info, "totalFoundBlocks") or _num(info, "foundBlocks")
        if total is not None:
            seen = self.data.setdefault("block_counts", {})
            if miner.sid in seen and total > seen[miner.sid]:
                self.data["blocks"].append({"miner": miner.name, "zeit": dt_util.now().isoformat()})
            seen[miner.sid] = total

    def _rollover(self) -> None:
        now = dt_util.now()
        today, month = now.date().isoformat(), now.strftime("%Y-%m")
        if self.data["day"] != today:
            for energy in self.data["energy"].values():
                energy["yesterday"] = round(energy["day"], 3)
                energy["day"] = 0.0
            self.data["day"] = today
        if self.data["month"] != month:
            for energy in self.data["energy"].values():
                energy["month"] = 0.0
            self.data["month"] = month

    # ----------------------------------------------------------------- Pool

    async def _poll_pool(self, _now: datetime | None) -> None:
        if self.address:
            try:
                client = await self._get_json(f"{self.pool_api}/client/{self.address}")
                if isinstance(client, dict):
                    self.pool_client = client
                    self.pool_ok = time.time()
                    self.pool_error = None
                    best = parse_diff(client.get("bestDifficulty"))
                    if best and best > self.data["best"]:
                        self.data["best"] = best
            except Exception as err:  # noqa: BLE001
                self.pool_error = str(err) or type(err).__name__
        try:
            network = await self._get_json(f"{self.pool_api}/network")
            if isinstance(network, dict) and network.get("difficulty"):
                self.pool_network = network
        except Exception:  # noqa: BLE001
            pass
        if self.network_difficulty() is None:
            try:
                async with self._session.get(
                    DIFFICULTY_FALLBACK, timeout=aiohttp.ClientTimeout(total=15)
                ) as resp:
                    self.fallback_difficulty = float((await resp.text()).strip())
            except Exception:  # noqa: BLE001
                pass
        self._notify()

    def pool_workers(self) -> list[dict[str, Any]]:
        return list((self.pool_client or {}).get("workers") or [])

    def pool_hashrate_ghs(self) -> float | None:
        workers = self.pool_workers()
        if not workers:
            return None if self.pool_client is None else 0.0
        total = 0.0
        for worker in workers:
            value = parse_diff(worker.get("hashRate")) or 0.0
            # public-pool meldet H/s
            total += value / 1e9
        return total

    def _worker_seen(self, name: str) -> bool:
        cutoff = time.time() - POOL_STALE
        for worker in self.pool_workers():
            if worker.get("name") != name:
                continue
            seen = dt_util.parse_datetime(str(worker.get("lastSeen") or ""))
            if seen is None or seen.timestamp() >= cutoff:
                return True
        return False

    # ----------------------------------------------------------- Auswertung

    def network_difficulty(self) -> float | None:
        if self.pool_network and self.pool_network.get("difficulty"):
            return float(self.pool_network["difficulty"])
        for miner in self.miners.values():
            value = _num(miner.info, "networkDifficulty")
            if value:
                return value
        return self.fallback_difficulty

    def block_height(self) -> int | None:
        if self.pool_network and self.pool_network.get("blocks"):
            return int(self.pool_network["blocks"])
        for miner in self.miners.values():
            value = _num(miner.info, "blockHeight")
            if value:
                return int(value)
        return None

    def total_ghs(self) -> float | None:
        values = [m.hashrate_ghs for m in self.miners.values() if m.hashrate_ghs is not None]
        return sum(values) if values else None

    def total_power(self) -> float | None:
        values = [m.power for m in self.miners.values() if m.power is not None]
        return sum(values) if values else None

    @staticmethod
    def efficiency(power: float | None, ghs: float | None) -> float | None:
        if not power or not ghs:
            return None
        return round(power / (ghs / 1000), 1)

    def block_seconds(self) -> float | None:
        """Erwartete Zeit bis zu einem Block in Sekunden."""
        difficulty, ghs = self.network_difficulty(), self.total_ghs()
        if not difficulty or not ghs:
            return None
        return difficulty * TWO_32 / (ghs * 1e9)

    def chance(self, days: float) -> float | None:
        seconds = self.block_seconds()
        if seconds is None:
            return None
        return 1 - math.exp(-days * 86400 / seconds)

    def energy(self, sid: str | None, period: str) -> float:
        if sid is not None:
            return round(self.data["energy"][sid][period], 3)
        return round(sum(e[period] for e in self.data["energy"].values()), 3)

    def problems(self, miner: Miner) -> list[str]:
        if miner.last_ok is None:
            return ["noch keine Antwort"]
        if not miner.online:
            minutes = int((time.time() - miner.last_ok) / 60)
            return [f"offline seit {minutes} min"]
        info = miner.info or {}
        found: list[str] = []
        uptime = _num(info, "uptimeSeconds") or 0
        ghs, ref = _num(info, "hashRate"), miner.reference_ghs()
        if ghs is not None and ref and uptime > 600 and ghs < HASHRATE_LOW * ref:
            found.append(f"Hashrate nur {round(100 * ghs / ref)} % vom Normalwert")
        temp = _num(info, "temp")
        if temp is not None and temp > TEMP_ASIC_MAX:
            found.append(f"ASIC {temp:.0f} °C (über {TEMP_ASIC_MAX:.0f} °C)")
        vr_temp = _num(info, "vrTemp")
        if vr_temp is not None and vr_temp > TEMP_VR_MAX:
            found.append(f"Spannungswandler {vr_temp:.0f} °C (über {TEMP_VR_MAX:.0f} °C)")
        rpm = _num(info, "fanrpm")
        if rpm is not None and rpm == 0 and (temp or 0) > 50:
            found.append("Lüfter steht")
        acc, rej = _num(info, "sharesAccepted") or 0, _num(info, "sharesRejected") or 0
        if acc + rej >= 100 and 100 * rej / (acc + rej) > REJECT_MAX:
            found.append(f"{100 * rej / (acc + rej):.1f} % abgelehnte Shares")
        error = _num(info, "errorPercentage")
        if error is not None and error > ERROR_MAX:
            found.append(f"{error:.1f} % Hash-Fehler")
        if info.get("isUsingFallbackStratum"):
            found.append("Fallback-Pool aktiv")
        pool_host = urlparse(self.pool_api).hostname or ""
        base = ".".join(pool_host.split(".")[-2:])
        stratum = str(info.get("stratumURL") or "")
        if base and stratum and base not in stratum:
            found.append(f"schürft nicht beim eingestellten Pool ({stratum})")
        if self.address and str(info.get("stratumUser") or "").split(".")[0] not in ("", self.address):
            found.append("andere Auszahlungsadresse eingestellt")
        worker = miner.worker_name()
        if worker and self.pool_client is not None and not self._worker_seen(worker):
            found.append(f"Pool kennt Worker „{worker}“ nicht oder seit über {POOL_STALE // 60} min nicht")
        if miner.reboot_at and time.time() - miner.reboot_at < 1800:
            found.append("kürzlich neu gestartet")
        if info.get("overheat_mode"):
            found.append("Überhitzungsschutz aktiv")
        return found

    def all_problems(self) -> list[str]:
        result = [f"{m.name}: {p}" for m in self.miners.values() for p in self.problems(m)]
        if self.address and self.pool_error and (self.pool_ok is None or time.time() - self.pool_ok > 3 * POOL_INTERVAL):
            result.append(f"Pool nicht erreichbar ({self.pool_error})")
        return result
