"""Register the full-screen panel and its static files. The panel is there while an entry is
loaded; the static paths cannot be unregistered (aiohttp), so they stay."""

from pathlib import Path

from homeassistant.components import frontend, panel_custom
from homeassistant.components.frontend import DATA_PANELS
from homeassistant.components.http import StaticPathConfig
from homeassistant.core import HomeAssistant, callback

from ..const import ALARM_SOUND_URL, DOMAIN, NAME, source_url

FRONTEND_DIR = Path(__file__).parent.parent / "frontend"


async def async_register_static(hass: HomeAssistant, version: str) -> None:
    """The panel's files, once in async_setup (the paths cannot be unregistered)."""
    await hass.http.async_register_static_paths(
        [
            StaticPathConfig(_base(version), str(FRONTEND_DIR), True),
            StaticPathConfig(ALARM_SOUND_URL, str(FRONTEND_DIR / "sounds" / "alarm.mp3"), True),
        ]
    )


def _base(version: str) -> str:
    return f"/{DOMAIN}_static/{version}"


async def async_register_panel(hass: HomeAssistant, version: str) -> None:
    """The sidebar entry; versioned URL = browsers fetch new files after every update. Safe to
    call again."""
    base = _base(version)
    if DOMAIN in hass.data.get(DATA_PANELS, {}):
        return
    await panel_custom.async_register_panel(
        hass,
        frontend_url_path=DOMAIN,
        webcomponent_name=f"{DOMAIN}-panel",
        sidebar_title=NAME,
        sidebar_icon="mdi:tablet-dashboard",
        module_url=f"{base}/{DOMAIN}-panel.js",
        config={"version": version, "source_url": source_url(version)},
        require_admin=False,
    )


@callback
def async_remove_panel(hass: HomeAssistant) -> None:
    """The sidebar entry goes with the last entry."""
    frontend.async_remove_panel(hass, DOMAIN, warn_if_unknown=False)
