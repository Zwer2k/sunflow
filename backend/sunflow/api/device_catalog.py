"""The device catalog: the user's permission, search and the values of one device."""

import logging
import math
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request

from sunflow import catalog_filters
from sunflow.config.models import DeviceCatalogSettings
from sunflow.device_catalog import DEFAULT_URL, CatalogError, DeviceCatalog, Kind, NotFoundError, QuotaError
from sunflow.i18n import t

_LOGGER = logging.getLogger(__name__)

router = APIRouter()

# As the catalog asks for it: words of at least 3 characters, at most 8 of them
MIN_WORD = 3
MAX_WORDS = 8


def _state(settings: DeviceCatalogSettings) -> dict[str, Any]:
    return {"enabled": settings.enabled, "allowed": settings.allowed, "url": settings.url, "default_url": DEFAULT_URL, "available": settings.enabled and bool(settings.url or DEFAULT_URL)}


@router.get("/config/device-catalog")
async def get_catalog(request: Request) -> dict[str, Any]:
    """Whether the catalog is switched on, may be asked and where it is."""
    return _state(request.app.state.store.load().device_catalog)


@router.put("/config/device-catalog")
async def set_catalog(request: Request, body: DeviceCatalogSettings) -> dict[str, Any]:
    """Switch the catalog on, allow or forbid asking it, and its address: the user's own decision, never taken for them."""
    store = request.app.state.store
    config = store.load()
    if body.allowed != config.device_catalog.allowed:
        _LOGGER.info("Asking the device catalog is %s", "allowed" if body.allowed else "no longer allowed")
    config.device_catalog = body
    store.save(config)
    return _state(body)


def _client(request: Request) -> tuple[DeviceCatalog, str]:
    """The client and the catalog's address; refused without the user's permission."""
    settings = request.app.state.store.load().device_catalog
    base = settings.url or DEFAULT_URL
    if not settings.enabled or not settings.allowed or not base:
        raise HTTPException(status_code=403, detail=t("Die Gerätedatenbank ist nicht freigegeben"))
    if getattr(request.app.state, "device_catalog", None) is None:
        request.app.state.device_catalog = DeviceCatalog(request.app.state.store.data_dir)
    return request.app.state.device_catalog, base


def _problem(err: CatalogError) -> HTTPException:
    match err:
        case QuotaError(wait_s=wait) if wait > 3600:
            return HTTPException(status_code=429, detail=t("Das Kontingent der Gerätedatenbank ist aufgebraucht. In etwa {hours} Stunden geht es weiter.", hours=math.ceil(wait / 3600)))
        case QuotaError():
            return HTTPException(status_code=429, detail=t("Zu viele Abfragen in kurzer Zeit. Versuche es gleich noch einmal."))
        case NotFoundError():
            return HTTPException(status_code=404, detail=t("Dieses Gerät steht nicht mehr in der Gerätedatenbank"))
    return HTTPException(status_code=502, detail=t("Die Gerätedatenbank antwortet nicht wie erwartet: {error}", error=str(err)))


@router.get("/device-catalog/module/filters")
async def get_filters(request: Request) -> dict[str, Any]:
    """What the advanced search can filter and sort modules by."""
    catalog, base = _client(request)
    try:
        return await catalog.filters(base)
    except CatalogError as err:
        raise _problem(err) from err


@router.get("/device-catalog/{kind}/search")
async def search_catalog(
    request: Request, kind: Kind, q: Annotated[str, Query(max_length=100)] = "", sort: str = "", page: Annotated[int, Query(ge=1, le=1000)] = 1
) -> dict[str, Any]:
    """Devices of a kind by manufacturer and model; modules also by filters (repeated for several values), sorted and page by page."""
    catalog, base = _client(request)
    try:
        params = catalog_filters.read(item for item in request.query_params.multi_items() if item[0] not in ("q", "sort", "page"))
        if params and kind != "module":
            raise ValueError(next(iter(params)))
        order = {"sort": catalog_filters.sort_key(sort)} if sort else {}
    except ValueError as err:
        raise HTTPException(status_code=422, detail=t("Diese Filter passen nicht: {error}", error=str(err)[:100])) from err
    # Words too short for the catalog are left out instead of refusing the whole search ("BYD HVS 10")
    words = [word for word in q.split() if len(word) >= MIN_WORD][:MAX_WORDS]
    if not words and (q.strip() or not params):
        raise HTTPException(status_code=422, detail=t("Mindestens ein Wort mit drei Zeichen eingeben"))
    try:
        return await catalog.search(base, kind, params | ({"q": " ".join(words)} if words else {}) | order | ({"page": str(page)} if page > 1 else {}))
    except CatalogError as err:
        raise _problem(err) from err


@router.get("/device-catalog/{kind}/{ident}")
async def get_catalog_device(request: Request, kind: Kind, ident: str) -> dict[str, Any]:
    """One device with its values as Sunflow keeps them (values), what its data sheet leaves open (missing) and where it comes from (ref)."""
    catalog, base = _client(request)
    try:
        return await catalog.device(base, kind, ident)
    except CatalogError as err:
        raise _problem(err) from err
