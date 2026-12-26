"""Which device of the device catalog values were taken from."""

from pydantic import BaseModel, ConfigDict, Field


class DeviceRef(BaseModel):
    """A device of the catalog as it was when chosen; the values themselves are copied, so nothing depends on the catalog later."""

    model_config = ConfigDict(extra="forbid")

    id: str = Field(min_length=1, max_length=64, description="Id in the device catalog.")
    manufacturer: str = Field(max_length=200, description="Manufacturer.")
    model: str = Field(max_length=200, description="Model.")
    datasheet_date: str | None = Field(default=None, max_length=20, description="Date of the data sheet (may be partial, e.g. 2024-05).")
    datasheet_url: str | None = Field(default=None, max_length=2000, pattern=r"^https?://", description="Address of the data sheet.")
