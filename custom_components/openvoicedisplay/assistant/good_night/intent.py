"""The good-night intent: lights off, then the evening routine merged with the wish."""

from typing import TYPE_CHECKING

from homeassistant.helpers import intent

from .const import INTENT_GOOD_NIGHT

if TYPE_CHECKING:
    from .setup import GoodNightModule


class GoodNightIntentHandler(intent.IntentHandler):
    intent_type = INTENT_GOOD_NIGHT
    description = "Good night: turns off the lights of the area, then the evening routine"

    def __init__(self, module: GoodNightModule) -> None:
        self._module = module

    async def async_handle(self, intent_obj: intent.Intent) -> intent.IntentResponse:
        speech = await self._module.good_night(
            intent_obj.device_id, intent_obj.text_input or "", intent_obj.language
        )
        response = intent_obj.create_response()
        response.async_set_speech(speech)  # set even when empty: no sentence template fills in
        return response
