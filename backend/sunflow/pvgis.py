"""Climate data of a place from PVGIS: a year's yield per kWp of a PV face, and the far horizon.

PVGIS is the Photovoltaic Geographical Information System of the European Commission's Joint
Research Centre, free and without registration. It is asked only after the user allowed it
(display.pvgis) and on their click, and it learns no more than it needs: the property's
coordinates rounded to about a kilometre, and each PV face's tilt and direction. Its results
are shown with their source (SOURCE), as PVGIS asks.
"""

import asyncio
from datetime import UTC, datetime
import logging
from typing import Any

import aiohttp

from sunflow.config.site import Fence, SiteScene, WithPv, surface_orientation

_LOGGER = logging.getLogger(__name__)

API = "https://re.jrc.ec.europa.eu/api/v5_3"
SOURCE = "PVGIS – © European Union, Joint Research Centre"
LINK = "https://joint-research-centre.ec.europa.eu/photovoltaic-geographical-information-system-pvgis_en"
# Losses of a whole plant against its modules' rated power (cables, inverter, dirt), in percent: PVGIS's usual value
SYSTEM_LOSS = 14
# Coordinates go out rounded: about a kilometre, the grid of the climate data is no finer
PLACE_DIGITS = 2
MAX_FACES = 24
TIMEOUT_S = 30
# A short breath between requests, far below the service's limit
PAUSE_S = 0.1


class PvgisError(Exception):
    """PVGIS could not be asked or did not answer as expected."""


def aspect(azimuth: float) -> float:
    """A compass direction (0 north, clockwise) as PVGIS counts it: 0 south, 90 west, -90 east."""
    return (azimuth % 360) - 180


def compass(pvgis_aspect: float) -> float:
    """PVGIS's direction (0 south, 90 west) as a compass direction."""
    return (pvgis_aspect + 180) % 360


def faces_of(scene: SiteScene) -> list[tuple[int, int]]:
    """The faces the scene's PV modules lie on, as (tilt, compass direction) in whole degrees, each once.

    A bifacial fence also counts its rear side, which looks the other way (not under a canopy).
    """
    faces: set[tuple[int, int]] = set()
    for obj in scene.objects:
        if not isinstance(obj, WithPv):
            continue
        parts = [(None, obj.pv), *((wing, wing.pv) for wing in getattr(obj, "wings", []))]
        for wing, arrays in parts:
            for array in arrays:
                azimuth, tilt = surface_orientation(scene, obj, array, wing)
                # Lying flat a face looks nowhere: south stands for it
                face = (round(tilt), round(azimuth) % 360 if azimuth is not None and tilt >= 1 else 180)
                faces.add(face)
                if isinstance(obj, Fence) and array.module.bifacial and not array.tilt:
                    faces.add((face[0], (face[1] + 180) % 360))
    return sorted(faces)[:MAX_FACES]


async def _get(session: aiohttp.ClientSession, tool: str, params: dict[str, Any]) -> dict[str, Any]:
    try:
        async with session.get(f"{API}/{tool}", params={**params, "outputformat": "json"}) as response:
            if response.status != 200:
                raise PvgisError(f"HTTP {response.status}: {(await response.text())[:200]}")
            data = await response.json(content_type=None)
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        raise PvgisError(str(err) or type(err).__name__) from err
    if not isinstance(data, dict) or "outputs" not in data:
        raise PvgisError("unexpected answer")
    return data


def _yield(data: dict[str, Any]) -> dict[str, Any]:
    """A year's and each month's yield in kWh per kWp from a PVcalc answer."""
    try:
        return {
            "yield": round(float(data["outputs"]["totals"]["fixed"]["E_y"]), 1),
            "monthly": [round(float(month["E_m"]), 1) for month in data["outputs"]["monthly"]["fixed"]],
        }
    except (KeyError, TypeError, ValueError) as err:
        raise PvgisError("unexpected answer") from err


async def fetch(latitude: float, longitude: float, faces: list[tuple[int, int]], session: aiohttp.ClientSession | None = None) -> dict[str, Any]:
    """Ask PVGIS for a place: the best face there and its yield, the yield of each given face, and the horizon.

    The horizon is left out of the yields (usehorizon=0): Sunflow's own shading counts it, with
    everything else that stands in the sun's way.
    """
    place = {"lat": round(latitude, PLACE_DIGITS), "lon": round(longitude, PLACE_DIGITS)}
    plant = {**place, "peakpower": 1, "loss": SYSTEM_LOSS, "usehorizon": 0}
    own = session is None
    session = session or aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=TIMEOUT_S))
    try:
        best = await _get(session, "PVcalc", {**plant, "optimalangles": 1})
        results = []
        for tilt, azimuth in faces:
            await asyncio.sleep(PAUSE_S)
            results.append({"tilt": tilt, "azimuth": azimuth} | _yield(await _get(session, "PVcalc", {**plant, "angle": tilt, "aspect": aspect(azimuth)})))
        await asyncio.sleep(PAUSE_S)
        horizon = await _get(session, "printhorizon", place)
    finally:
        if own:
            await session.close()
    try:
        mounting = best["inputs"]["mounting_system"]["fixed"]
        meteo = best["inputs"]["meteo_data"]
        optimal = {"tilt": mounting["slope"]["value"], "azimuth": compass(mounting["azimuth"]["value"])} | _yield(best)
        # Around the compass once, from north: PVGIS gives south-based directions and both ends of the circle
        profile = sorted({(compass(point["A"]), float(point["H_hor"])) for point in horizon["outputs"]["horizon_profile"]})
    except (KeyError, TypeError, ValueError) as err:
        raise PvgisError("unexpected answer") from err
    return {
        "source": SOURCE, "link": LINK, "fetched": datetime.now(UTC).isoformat(),
        "latitude": place["lat"], "longitude": place["lon"],
        "database": meteo.get("radiation_db"), "years": [meteo.get("year_min"), meteo.get("year_max")], "system_loss": SYSTEM_LOSS,
        "optimal": optimal, "faces": results, "horizon": [[direction, height] for direction, height in profile],
    }
