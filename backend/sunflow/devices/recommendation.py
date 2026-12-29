"""A better way to connect a device than the one found, named by its profile (recommends)."""

from typing import Any

from sunflow.i18n import language, t

from .catalog import source_url
from .discovery import Snapshot
from .profiles import ProfileLibrary


def recommendation(library: ProfileLibrary, snapshot: Snapshot, profile_id: str | None) -> dict[str, str | None] | None:
    """Text and link for the setup and the device's page, None when the profile recommends nothing."""
    spec = library.profiles.get(profile_id or "", {}).get("recommends")
    if spec is None:
        return None
    better = library.profiles[spec["profile"]]
    integration = better["match"]["integration"]
    reason = spec["reason_en"] if language() == "en" and spec.get("reason_en") else spec["reason"]
    if any(entry["domain"] == integration for entry in snapshot.entries):
        text = t(
            "Empfehlung: Verwende für dieses Gerät die Integration „{integration}“, die hier schon eingerichtet ist. {reason} Übernimm es nur dort und nicht zusätzlich hier, sonst zählt und steuert Sunflow es doppelt.",
            integration=integration, reason=reason,
        )
    else:
        text = t("Empfehlung: Binde dieses Gerät besser über die Integration „{integration}“ ein. {reason}", integration=integration, reason=reason)
    return {"text": text, "url": source_url(better)}
