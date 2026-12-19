"""Assist speech is cleaned; the chat log keeps the raw Muse reply."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest
from homeassistant.components.conversation.chat_log import ChatLog
from homeassistant.core import HomeAssistant

from custom_components.muse_conversation.conversation import MuseConversationEntity
from custom_components.muse_conversation.tts_clean import (
    FALLBACK_SPEECH,
    sanitize_for_speech,
)


@pytest.mark.parametrize(
    ("raw", "spoken"),
    [
        (
            "Hier sind **5 °C** und 80 % Regen.",
            "Hier sind 5 Grad Celsius und 80 Prozent Regen.",
        ),
        (
            "Es weht mit 12 km/h und 3 mm Regen.",
            "Es weht mit 12 Kilometer pro Stunde und 3 Millimeter Regen.",
        ),
        ("Das kostet 5 €, z. B. heute.", "Das kostet 5 Euro, zum Beispiel heute."),
        (
            "Siehe [Bericht](https://example.com/x) ![Bild](https://x/y.png) Ende.",
            "Siehe Bericht Ende.",
        ),
        (
            "Die wichtigsten:\n\n- **A** ist toll.\n- **B** auch.",
            "Die wichtigsten. A ist toll. B auch.",
        ),
        ("| Name | Wert |\n|---|---|\n| A | 1 |", "Name, Wert. A, 1."),
        ("1.200 Menschen, 7,6 Punkte.", "1200 Menschen, 7,6 Punkte."),
        (
            "[[hatch_widget:widget-13fe32a4-dc94-4d57-a4c4-f6775d09969c]]",
            FALLBACK_SPEECH,
        ),
        ("Erledigt [[hatch_widget:widget-1]] mit Gruß.", "Erledigt mit Gruß."),
        (
            "[lustig]Hallo ich bin Sandy. [traurig] Das ist aber Schade.",
            "[lustig]Hallo ich bin Sandy. [traurig] Das ist aber Schade.",
        ),
        (
            "[lustig]\nHallo ich bin Sandy.\n\n[traurig]\nDas ist aber Schade.",
            "[lustig] Hallo ich bin Sandy. [traurig] Das ist aber Schade.",
        ),
        ("[lustig] Hallo [traurig] Tschüss.", "[lustig] Hallo [traurig] Tschüss."),
        ("[lustig]", "[lustig]"),
        (
            "**Hallo** [lustig] Welt [[hatch_widget:widget-1]]",
            "Hallo [lustig] Welt.",
        ),
        ("Alles gut, bis morgen.", "Alles gut, bis morgen."),
    ],
)
def test_sanitize_for_speech(raw, spoken):
    assert sanitize_for_speech(raw) == spoken


def test_sanitize_for_speech_is_idempotent():
    raw = "**5 °C** und 80 % Regen, siehe [Bericht](https://example.com)."
    once = sanitize_for_speech(raw)
    assert sanitize_for_speech(once) == once


async def test_speech_is_cleaned_but_chat_log_keeps_raw_reply(tmp_path):
    hass = HomeAssistant(str(tmp_path))
    raw = "[lustig] Es sind **5 °C** und 80 % Regen. [[hatch_widget:widget-1]]"
    client = SimpleNamespace(async_send_message=AsyncMock(return_value=raw))
    entity = MuseConversationEntity(SimpleNamespace(entry_id="config-1"), client)
    chat_log = ChatLog(hass, "ha:1")
    user = SimpleNamespace(
        text="Weather",
        language="de",
        agent_id="conversation.muse",
        conversation_id=None,
    )
    result = await entity._async_handle_message(user, chat_log)
    assert (
        result.response.as_dict()["speech"]["plain"]["speech"]
        == "[lustig] Es sind 5 Grad Celsius und 80 Prozent Regen."
    )
    assert chat_log.content[-1].content == raw
