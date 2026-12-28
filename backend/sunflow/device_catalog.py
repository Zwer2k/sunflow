"""Data sheet values of PV modules and batteries from a device catalog (sunflow-catalog).

The catalog is asked only after the user allowed it, and only when they search or choose a device.
Sent are the search text, the chosen filters and a key of this installation the catalog hands out (no name, no place,
nothing about the plant). The browser never talks to the catalog: the key stays here. What is chosen
is copied into the configuration, so nothing in Sunflow needs the catalog afterwards.

Answers come from outside: only known fields are taken over, each checked against Sunflow's own model.
"""

import asyncio
from collections import OrderedDict
from collections.abc import Callable
import json
import logging
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, urlsplit

import aiohttp
from pydantic import BaseModel, ValidationError

from sunflow import catalog_filters
from sunflow.config.device_ref import DeviceRef
from sunflow.config.models import BatteryScenario
from sunflow.config.site import Module
from sunflow.log_state import Conditions, load_json

_LOGGER = logging.getLogger(__name__)

Kind = Literal["module", "storage"]
Params = dict[str, str | list[str]]
PATHS: dict[Kind, str] = {"module": "/v1/modules", "storage": "/v1/products/storage"}
# Where the user set no address; empty: the catalog is not offered (there is no public one yet)
DEFAULT_URL = ""
KEY_FILE = "catalog_key.json"
TIMEOUT_S = 10
MAX_ANSWER_BYTES = 1_000_000
# Repeated searches and a device opened again cost none of the catalog's daily quota
CACHE_SIZE = 200
# What a search hit shows, by kind; everything else of an answer is dropped
HIT_TEXTS = ("id", "manufacturer", "model", "series", "datasheet_date")
HIT_NUMBERS: dict[Kind, tuple[str, ...]] = {
    "module": ("pmax_w", "length_mm", "width_mm", "efficiency_pct", "weight_kg"),
    "storage": ("usable_capacity_kwh", "nominal_capacity_kwh"),
}
CELL_COLORS = {"black": "#14161c", "dark_blue": "#1b2a4c", "blue": "#24427c"}
HALF_CUT = {"half": True, "third": True, "full": False}


class CatalogError(Exception):
    """The catalog did not answer as expected."""


class QuotaError(CatalogError):
    """The catalog's limit for this installation is reached; wait_s seconds until it answers again."""

    def __init__(self, wait_s: int) -> None:
        """Keep how long to wait."""
        super().__init__("quota exceeded")
        self.wait_s = wait_s


class NotFoundError(CatalogError):
    """The catalog does not know the device (any more)."""


async def _send(method: str, url: str, key: str | None, params: Params) -> tuple[int, int, Any]:
    """One request: status, seconds to wait (Retry-After) and the JSON answer. A redirect is not followed: the key goes to nobody else."""
    headers = {"Authorization": f"Bearer {key}"} if key else {}
    try:
        async with (
            aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT_S)) as session,
            session.request(method, url, params=params, headers=headers, allow_redirects=False) as response,
        ):
            body = await response.content.read(MAX_ANSWER_BYTES + 1)
            while len(body) <= MAX_ANSWER_BYTES and (more := await response.content.read(MAX_ANSWER_BYTES + 1 - len(body))):
                body += more
            wait = response.headers.get("Retry-After", "")
            status = response.status
    except (aiohttp.ClientError, TimeoutError, OSError) as err:
        raise CatalogError(str(err) or type(err).__name__) from err
    if len(body) > MAX_ANSWER_BYTES:
        raise CatalogError("the answer is too large")
    try:
        data = json.loads(body)
    except ValueError as err:
        raise CatalogError(f"HTTP {status}, no JSON") from err
    return status, int(wait) if wait.isdigit() else 0, data


class DeviceCatalog:
    """The client: holds this installation's key and the last answers."""

    def __init__(self, data_dir: Path) -> None:
        """Load the key, if one was handed out before."""
        self._path = data_dir / KEY_FILE
        self._stored: dict[str, str] = load_json(self._path, {})
        self._lock = asyncio.Lock()
        self._cache: OrderedDict[tuple[str, ...], Any] = OrderedDict()
        self._conditions = Conditions(_LOGGER)

    async def _key(self, base: str, refused: str | None = None) -> str:
        """The key for this catalog; a new one where there is none, or where the stored one was just refused."""
        async with self._lock:
            if self._stored.get("url") == base and self._stored.get("key") not in (None, refused):
                return self._stored["key"]
            status, wait, data = await _send("POST", f"{base}/v1/installations", None, {})
            if status == 429:
                raise QuotaError(wait)
            key = data.get("key") if isinstance(data, dict) else None
            if status != 200 or not isinstance(key, str) or not key.isprintable():
                raise CatalogError(f"no key (HTTP {status})")
            self._stored = {"url": base, "key": key}
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._path.touch(mode=0o600)
            self._path.write_text(json.dumps(self._stored))
            _LOGGER.info("The device catalog gave this installation a key")
            return key

    async def _get(self, base: str, path: str, params: Params) -> dict[str, Any]:
        cached = (base, path, *(f"{name}={value}" for name, value in sorted(params.items())))
        if cached in self._cache:
            self._cache.move_to_end(cached)
            return self._cache[cached]
        try:
            data = await self._ask(base, path, params)
        except (QuotaError, NotFoundError):
            raise
        except CatalogError as err:
            self._conditions.failed(base, "Device catalog not available: %s", err)
            raise
        self._conditions.ok(base)
        self._cache[cached] = data
        while len(self._cache) > CACHE_SIZE:
            self._cache.popitem(last=False)
        return data

    async def _ask(self, base: str, path: str, params: Params) -> dict[str, Any]:
        key = await self._key(base)
        status, wait, data = await _send("GET", f"{base}{path}", key, params)
        if status == 401:
            key = await self._key(base, refused=key)
            status, wait, data = await _send("GET", f"{base}{path}", key, params)
        if status == 429:
            raise QuotaError(wait)
        if status == 404:
            raise NotFoundError("no such device")
        if status != 200 or not isinstance(data, dict):
            raise CatalogError(f"HTTP {status}")
        return data

    async def filters(self, base: str) -> dict[str, Any]:
        """What modules can be filtered and sorted by; a catalog that does not say so takes a text and the power."""
        try:
            answer = await self._get(base, f"{PATHS['module']}/filters", {})
        except NotFoundError:
            answer = None
        return catalog_filters.offered(answer)

    async def search(self, base: str, kind: Kind, params: Params) -> dict[str, Any]:
        """The devices matching a text and filters, only with the fields a list shows, and which page of how many (None: not told)."""
        data = await self._get(base, f"{PATHS[kind]}/search", params)
        results = data.get("results")
        if not isinstance(results, list):
            raise CatalogError("unexpected answer")
        counts = {name: data[name] if type(data.get(name)) is int else None for name in ("total", "page", "pages")}
        return {"results": [hit for item in results if (hit := _hit(kind, item)) is not None], **counts}

    async def device(self, base: str, kind: Kind, ident: str) -> dict[str, Any]:
        """A device with its values as Sunflow keeps them."""
        data = await self._get(base, f"{PATHS[kind]}/{quote(ident, safe='')}", {})
        try:
            return MAPPERS[kind](data)
        except (AttributeError, KeyError, TypeError, ValidationError) as err:
            raise CatalogError("unexpected answer") from err


def _hit(kind: Kind, item: Any) -> dict[str, Any] | None:
    if not isinstance(item, dict) or not all(isinstance(item.get(name), str) for name in ("id", "manufacturer", "model")):
        return None
    texts = {name: item[name][:200] if isinstance(item.get(name), str) else None for name in HIT_TEXTS}
    texts["model"] = _model(item)
    numbers = {name: _number(item.get(name)) for name in HIT_NUMBERS[kind]}
    sides = {"bifacial": item["bifacial"] if isinstance(item.get("bifacial"), bool) else None} if kind == "module" else {}
    return texts | numbers | sides | {"checked": item.get("status") == "ok", "source": "cec" if item.get("source") == "cec" else "datasheet"}


def _model(data: dict[str, Any]) -> str:
    """The model without the manufacturer some data sheets repeat in it ("BYD BYD Battery-Box")."""
    maker, model = data["manufacturer"], data["model"]
    rest = model[len(maker):].strip() if model.lower().startswith(f"{maker.lower()} ") else ""
    return (rest or model)[:200]


def _number(value: Any) -> float | None:
    return float(value) if isinstance(value, int | float) and not isinstance(value, bool) else None


def _scaled(value: Any, factor: float) -> float | None:
    number = _number(value)
    return None if number is None else round(number * factor, 4)


def _accepted(model: type[BaseModel], values: dict[str, Any]) -> dict[str, Any]:
    """The values Sunflow's own model takes; unknown ones and those out of its range are left out."""
    kept = {}
    for name, value in values.items():
        if value is None:
            continue
        try:
            model.__pydantic_validator__.validate_assignment(model.model_construct(), name, value)
        except ValidationError:
            continue
        kept[name] = value
    return kept


def _ref(data: dict[str, Any]) -> dict[str, Any]:
    url = (data.get("links") or {}).get("url")
    linked = isinstance(url, str) and urlsplit(url).scheme in ("http", "https") and len(url) <= 2000
    date = data.get("datasheet_date")
    return DeviceRef(
        id=data["id"], manufacturer=data["manufacturer"][:200], model=_model(data),
        datasheet_date=date[:20] if isinstance(date, str) else None, datasheet_url=url if linked else None,
    ).model_dump()


def _answer(data: dict[str, Any], values: dict[str, Any], wanted: tuple[str, ...]) -> dict[str, Any]:
    return {"ref": _ref(data), "values": values, "missing": [name for name in wanted if name not in values], "checked": data.get("status") == "ok"}


def _yearly_losses(warranty: dict[str, Any]) -> tuple[float | None, float | None]:
    """The most a module may lose in its first and in each later year, in percent; the later years from the guaranteed end where only that is stated."""
    first, later = _number(warranty.get("degradation_first_year_pct")), _number(warranty.get("degradation_annual_pct"))
    years, end = _number(warranty.get("power_years")), _number(warranty.get("power_end_pct"))
    if later is None and years and end and years > 1:
        later = round((100 - end) / years if first is None else (100 - first - end) / (years - 1), 3)
    return first, later


def module_values(data: dict[str, Any]) -> dict[str, Any]:
    """A PV module of the catalog as a module of the property."""
    listed = data.get("cec")
    electric = listed or data["class"]
    fields = listed or data["fields"]
    # The CEC list names its few values without sections
    temperature = listed or fields.get("temperature") or {}
    first_year_loss, yearly_loss = _yearly_losses(fields.get("warranty") or {})
    values = _accepted(Module, {
        "width": _scaled(fields.get("width_mm"), 0.001),
        "height": _scaled(fields.get("length_mm"), 0.001),
        "power_wp": _number(electric.get("pmax_w")),
        "current_a": _number(electric.get("imp_a")),
        "bifacial": fields.get("bifacial"),
        "bifaciality": _scaled(fields.get("bifaciality_pct"), 0.01),
        "half_cut": HALF_CUT.get((fields.get("cell") or {}).get("cut")),
        "temp_coefficient": _number(temperature.get("pmax_pct_per_k")),
        "noct": _number(temperature.get("noct_c")),
        "first_year_loss": first_year_loss,
        "yearly_loss": yearly_loss,
        "color": CELL_COLORS.get((fields.get("appearance") or {}).get("cell_color")),
    })
    return _answer(data, values, ("width", "height", "power_wp", "current_a"))


def battery_values(data: dict[str, Any]) -> dict[str, Any]:
    """A battery of the catalog as a scenario of the battery comparison."""
    stated = data["values"]
    usable, nominal = _number(stated.get("usable_capacity_kwh")), _number(stated.get("nominal_capacity_kwh"))
    # Data sheets that only state the usable energy: all of it is usable
    capacity = nominal or usable
    share = min(100.0, round(100 * usable / capacity, 1)) if usable and capacity else _number(stated.get("depth_of_discharge_pct"))
    values = _accepted(BatteryScenario, {
        "name": f"{data['manufacturer']} {_model(data)}"[:60],
        "capacity_kwh": capacity,
        "usable_pct": share,
        "max_charge_kw": _scaled(stated.get("max_charge_power_w"), 0.001),
        "max_discharge_kw": _scaled(stated.get("max_discharge_power_w"), 0.001),
        "efficiency_pct": _number(stated.get("round_trip_efficiency_pct")),
        "cycles": _number(stated.get("warranty_cycles")),
    })
    return _answer(data, values, ("capacity_kwh", "usable_pct", "max_charge_kw", "max_discharge_kw", "efficiency_pct", "cycles"))


MAPPERS: dict[Kind, Callable[[dict[str, Any]], dict[str, Any]]] = {"module": module_values, "storage": battery_values}
