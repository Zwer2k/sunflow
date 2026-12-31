"""Pictures of building plans under the floor plans of the property page."""

import asyncio
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, Request, Response

from sunflow.config.plan_pictures import MAX_BYTES, PictureFit, PlanPictures
from sunflow.i18n import t

# Not below /scene: /scene/{site_id} takes any name
router = APIRouter()

SiteId = Annotated[str, Query(pattern=r"^[a-z0-9_-]{1,40}$")]
BuildingId = Annotated[str, Query(min_length=1, max_length=40)]
Floor = Annotated[int, Query(ge=-1, le=20)]


def _pictures(request: Request) -> PlanPictures:
    return PlanPictures(request.app.state.store.data_dir)


@router.get("/site-pictures")
async def list_plan_pictures(request: Request, site: SiteId) -> list[dict[str, Any]]:
    """Which floors of a property's buildings have a picture of their plan, and how it lies under the floor plan."""
    found = await asyncio.to_thread(_pictures(request).listed, site)
    return [picture.model_dump(mode="json", exclude={"site", "type"}) for picture in found]


@router.get("/site-picture")
async def get_plan_picture(request: Request, site: SiteId, building: BuildingId, floor: Floor) -> Response:
    """The picture itself."""
    found = await asyncio.to_thread(_pictures(request).content, site, building, floor)
    if found is None:
        raise HTTPException(status_code=404, detail="No picture")
    content, kind = found
    # Private, and never anything but a picture to a browser
    return Response(content, media_type=kind, headers={"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff"})


@router.put("/site-picture")
async def set_plan_picture(request: Request, site: SiteId, building: BuildingId, floor: Floor) -> dict[str, Any]:
    """Keep a picture (the request's body: JPEG, PNG or WebP) for a floor, in place of the one before."""
    content = bytearray()
    async for chunk in request.stream():
        content += chunk
        if len(content) > MAX_BYTES:
            raise HTTPException(status_code=413, detail=t("Das Bild ist zu groß"))
    try:
        picture = await asyncio.to_thread(_pictures(request).put, site, building, floor, bytes(content))
    except ValueError as err:
        raise HTTPException(status_code=415, detail=t("Nur Bilder als JPEG, PNG oder WebP")) from err
    except OverflowError as err:
        raise HTTPException(status_code=409, detail=t("Zu viele Bilder: zuerst eines entfernen")) from err
    return picture.model_dump(mode="json", exclude={"site", "type"})


@router.put("/site-picture/fit")
async def set_plan_picture_fit(request: Request, body: PictureFit, site: SiteId, building: BuildingId, floor: Floor) -> dict[str, Any]:
    """Settle where a floor's picture lies under its plan."""
    picture = await asyncio.to_thread(_pictures(request).set_fit, site, building, floor, body)
    if picture is None:
        raise HTTPException(status_code=404, detail="No picture")
    return picture.model_dump(mode="json", exclude={"site", "type"})


@router.delete("/site-picture")
async def delete_plan_picture(request: Request, site: SiteId, building: BuildingId, floor: Floor) -> dict[str, bool]:
    """Delete a floor's picture."""
    return {"removed": await asyncio.to_thread(_pictures(request).remove, site, building, floor)}
