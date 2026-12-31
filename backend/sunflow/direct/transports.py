"""How a direct device is read and written: Modbus TCP registers or an HTTP/JSON API."""

from typing import Any, Protocol

import aiohttp

from .codec import decode, decode_text, encode, words
from .modbus import ModbusError, ModbusTcpClient, ModbusUnreachable


class TransportError(Exception):
    """A value could not be read or written."""


class Unreachable(TransportError):
    """The device does not answer at all: the next request would wait for its timeout too."""


class Transport(Protocol):
    """Reads profile points and runs write steps of one device."""

    async def read(self, point: dict[str, Any]) -> float | str:
        """Value of a point of the profile's connection (text for a text point or a mapped state)."""

    async def write(self, spec: dict[str, Any], value: Any) -> None:
        """Run a write step (its spec from the profile) with the resolved value."""

    async def close(self) -> None:
        """Release the connection."""


class ModbusTransport:
    """Points and steps are registers: address, type, encoding, scale."""

    def __init__(self, host: str, port: int, unit_id: int, word_order: str = "big") -> None:
        """Initialize the transport."""
        self.client = ModbusTcpClient(host, port, unit_id)
        self._word_order = word_order

    async def read(self, point: dict[str, Any]) -> float | str:
        """Read a register or coil; text, bit masks and state names as the point says."""
        encoding = point.get("encoding", "uint16")
        try:
            if point.get("type") == "coil":
                return mapped(float(await self.client.read_coil(point["address"])), point)
            if encoding == "string":
                regs = await self.client.read(point["address"], point["length"], point.get("type", "holding"))
                return state_name(decode_text(regs), point)
            regs = await self.client.read(point["address"], words(encoding), point.get("type", "holding"))
        except ModbusUnreachable as err:
            raise Unreachable(str(err)) from err
        except ModbusError as err:
            raise TransportError(str(err)) from err
        raw = decode(regs, encoding, 1.0, self._word_order)
        if "mask" in point or "shift" in point:
            raw = float((int(raw) >> point.get("shift", 0)) & point.get("mask", -1))
        return mapped(raw * point.get("scale", 1.0), point)

    async def write(self, spec: dict[str, Any], value: Any) -> None:
        """Write a holding register or a coil."""
        try:
            if spec.get("type") == "coil":
                await self.client.write_coil(spec["address"], bool(float(value)))
                return
            regs = encode(float(value), spec.get("encoding", "uint16"), spec.get("scale", 1.0), self._word_order)
            await self.client.write(spec["address"], regs)
        except ModbusError as err:
            raise TransportError(str(err)) from err

    async def close(self) -> None:
        """Close the TCP connection."""
        await self.client.close()


def mapped(value: float, point: dict[str, Any]) -> float | str:
    """A numeric status as its name ("states": {1: "B", ...}); unknown values stay numbers."""
    states = point.get("states")
    if not states:
        return value
    if value != int(value):
        return value
    # YAML keys may be numbers or text
    return states.get(int(value), states.get(str(int(value)), value))


def state_name(text: str, point: dict[str, Any]) -> str:
    """A text status, renamed by the point's states (e.g. "B1" -> "B") or kept."""
    states = point.get("states") or {}
    return states.get(text, text)


def json_value(data: Any, path: str) -> Any:
    """Value at a dotted path ("Body.Data.Site.P_PV"; list items by index)."""
    for part in path.split(".") if path else []:
        data = data[int(part)] if isinstance(data, list) else data[part]
    return data


class HttpTransport:
    """Points are JSON values of GET requests; steps are requests with a templated body.

    remote: the device behind a gateway (e.g. an EEBUS wallbox's SKI), put in for "{remote}" in paths.
    """

    def __init__(self, host: str, port: int, remote: str | None = None, headers: dict[str, str] | None = None) -> None:
        """Initialize the transport; headers go with every request (e.g. the EEBUS App's token)."""
        self.base = f"http://{host}:{port}"
        self._remote = remote or ""
        self._headers = headers or {}
        self._session: aiohttp.ClientSession | None = None
        # One poll reads several points of the same document
        self._documents: dict[str, Any] = {}

    def new_poll(self) -> None:
        """Forget the documents of the previous poll."""
        self._documents = {}

    async def _session_(self) -> aiohttp.ClientSession:
        if self._session is None:
            self._session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=5), headers=self._headers)
        return self._session

    def _path(self, path: str) -> str:
        return path.replace("{remote}", self._remote)

    async def read(self, point: dict[str, Any]) -> float | str | None:
        """Read a JSON value: a number, a named state (true/false count as 1/0), None when null."""
        path = self._path(point["path"])
        try:
            if path not in self._documents:
                session = await self._session_()
                async with session.get(self.base + path) as response:
                    response.raise_for_status()
                    self._documents[path] = await response.json(content_type=None)
            value = json_value(self._documents[path], point.get("json", ""))
            if value is None:
                # Not known right now (e.g. no car plugged in): unknown, not an error
                return None
            if isinstance(value, str):
                return state_name(value, point)
            return mapped(float(value) * point.get("scale", 1.0), point)
        except (aiohttp.ClientConnectionError, TimeoutError) as err:
            raise Unreachable(f"{path}: {err or type(err).__name__}") from err
        except (aiohttp.ClientError, KeyError, IndexError, TypeError, ValueError) as err:
            raise TransportError(f"{path}: {err}") from err

    async def write(self, spec: dict[str, Any], value: Any) -> None:
        """Send the request; value is the resolved body."""
        session = await self._session_()
        path = self._path(spec["path"])
        try:
            async with session.request(spec.get("method", "POST"), self.base + path, json=value) as response:
                response.raise_for_status()
        except (aiohttp.ClientError, TimeoutError) as err:
            raise TransportError(f"{path}: {err}") from err

    async def close(self) -> None:
        """Close the HTTP session."""
        if self._session is not None:
            await self._session.close()
            self._session = None


def make_transport(
    connection: dict[str, Any],
    host: str,
    port: int | None,
    unit_id: int | None,
    remote: str | None = None,
    headers: dict[str, str] | None = None,
) -> Transport:
    """Transport for a profile connection and the device's address (port and unit id default to the profile's)."""
    match connection["type"]:
        case "modbus_tcp":
            unit = unit_id if unit_id is not None else connection.get("unit_id", 1)
            return ModbusTransport(host, port or connection.get("port", 502), unit, connection.get("word_order", "big"))
        case "http":
            return HttpTransport(host, port or connection.get("port", 80), remote, headers)
    raise ValueError(f"Unknown connection type {connection['type']}")
