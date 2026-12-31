"""Pictures of building plans laid under the floor plans of the property page, to trace walls over them.

A drawing aid, kept as files beside the configuration and apart from the scene: not part of its export
or its earlier versions, not shown to an assistant. One picture for each floor of a building, with the
places in it where the house's four corners are: they settle how it lies under the plan.
"""

from datetime import UTC, datetime
import hashlib
import logging
from pathlib import Path
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, ValidationError

_LOGGER = logging.getLogger(__name__)

PICTURES_DIR = "plan_pictures"
# The page scales photos down before it sends them: a plan stays readable with much less
MAX_BYTES = 6 * 1024 * 1024
MAX_PICTURES = 60
# What a browser shows as a picture and nothing else, by its first bytes
_KINDS = {b"\xff\xd8\xff": "image/jpeg", b"\x89PNG\r\n\x1a\n": "image/png"}

# A share of the picture's width or height; the house may reach out of a picture that shows part of it
Share = Annotated[float, Field(ge=-20, le=20)]


class PictureFit(BaseModel):
    """Where the four corners of the building are in the picture."""

    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    points: list[tuple[Share, Share]] = Field(
        min_length=4,
        max_length=4,
        description="Back left, back right, front right, front left of the building without its wings, as shares of the picture's width and height.",
    )


class PlanPicture(BaseModel):
    """What is kept of a picture beside its file."""

    model_config = ConfigDict(extra="ignore")

    site: str
    building: str
    floor: int
    type: str
    saved: datetime
    fit: PictureFit | None = None


def kind_of(content: bytes) -> str | None:
    """The media type of a picture browsers show; None for anything else."""
    if content[:4] == b"RIFF" and content[8:12] == b"WEBP":
        return "image/webp"
    return next((kind for start, kind in _KINDS.items() if content.startswith(start)), None)


class PlanPictures:
    """The pictures in the data directory, each with a small file telling what it is."""

    def __init__(self, data_dir: Path) -> None:
        self._dir = data_dir / PICTURES_DIR

    def _path(self, site: str, building: str, floor: int) -> Path:
        # Ids of buildings may hold any character: never part of a file name
        name = hashlib.sha256(f"{site}\0{building}\0{floor}".encode()).hexdigest()[:32]
        return self._dir / f"{name}.json"

    def _write(self, path: Path, content: bytes) -> None:
        self._dir.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f"{path.suffix}.tmp")
        tmp.write_bytes(content)
        tmp.replace(path)

    def _read(self, path: Path) -> PlanPicture | None:
        try:
            return PlanPicture.model_validate_json(path.read_bytes())
        except FileNotFoundError:
            return None
        except ValidationError as err:
            _LOGGER.warning("The record of a plan picture is unreadable, the picture is left out: %s", err)
            return None

    def listed(self, site: str | None = None) -> list[PlanPicture]:
        """All pictures, or those of a property."""
        found = [picture for path in sorted(self._dir.glob("*.json")) if (picture := self._read(path)) is not None]
        return [picture for picture in found if site is None or picture.site == site]

    def content(self, site: str, building: str, floor: int) -> tuple[bytes, str] | None:
        """A picture's bytes and media type."""
        path = self._path(site, building, floor)
        picture = self._read(path)
        try:
            return None if picture is None else (path.with_suffix(".picture").read_bytes(), picture.type)
        except FileNotFoundError:
            return None

    def put(self, site: str, building: str, floor: int, content: bytes) -> PlanPicture:
        """Keep a picture for a floor in place of the one before; where it lies is to be settled anew."""
        kind = kind_of(content)
        if kind is None:
            raise ValueError("not a picture")
        path = self._path(site, building, floor)
        if not path.exists() and len(self.listed()) >= MAX_PICTURES:
            raise OverflowError("too many pictures")
        picture = PlanPicture(site=site, building=building, floor=floor, type=kind, saved=datetime.now(UTC))
        self._write(path.with_suffix(".picture"), content)
        self._write(path, picture.model_dump_json().encode())
        return picture

    def set_fit(self, site: str, building: str, floor: int, fit: PictureFit) -> PlanPicture | None:
        """Settle where a picture lies under the plan; None without one."""
        path = self._path(site, building, floor)
        picture = self._read(path)
        if picture is None:
            return None
        picture.fit = fit
        self._write(path, picture.model_dump_json().encode())
        return picture

    def remove(self, site: str, building: str, floor: int) -> bool:
        """Delete a picture; whether there was one."""
        path = self._path(site, building, floor)
        there = path.exists()
        path.unlink(missing_ok=True)
        path.with_suffix(".picture").unlink(missing_ok=True)
        return there

    def keep_only(self, site: str, buildings: set[str]) -> None:
        """Delete the pictures of a property's buildings that are gone for good."""
        for picture in self.listed(site):
            if picture.building not in buildings:
                self.remove(site, picture.building, picture.floor)
