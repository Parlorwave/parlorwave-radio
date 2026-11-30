"""Custom-voice preview on a slow voice engine, Home Assistant side (owner
decision, 11-18 evening).

  1  the integration waits 90 s for a preview (it was 60 s): longer than the
     backend's 75 s, so the answer shown is the backend's own (row 8b); every
     other voice allowance is unchanged, and the Booth's wait for a new
     voice's test line (a preview) no longer promises "up to a minute"
  2  slow is not unreachable: the backend's own slow answer (504,
     voice_engine_slow) reaches the panel as its sentence, and when THIS
     client gives up waiting it says the preview took too long -- not that
     the service is unreachable at an address; a service that cannot be
     reached keeps the words it had
"""

import asyncio
import unittest

from harness import BACKEND_SRC, CROSS_REPO
from test_custom_voice_enrollment import _Binary
from test_custom_voice_reliability_ha import PANEL, ShelfBackend, run_ws, setup

from custom_components.parlorwave_radio import api

AUDIO = b"RIFF" + b"\0" * 400


class _Audio:
    status = 200
    headers = {"Content-Type": "audio/wav"}

    async def read(self):
        return AUDIO


class PreviewBackend(ShelfBackend):
    """The shelf backend plus /voices/preview, answering what a test sets."""

    def __init__(self, **kw):
        super().__init__(**kw)
        self.preview = lambda: _Audio()

    async def request(self, method, url, json=None, headers=None, timeout=None,
                      data=None):
        path = "/" + url.split("//", 1)[-1].split("/", 1)[1].split("?", 1)[0]
        if path == "/voices/preview":
            self.timeouts[path] = timeout
            self.calls.append({"method": method, "path": path, "json": json})
            return self.preview()
        return await super().request(method, url, json=json, headers=headers,
                                     timeout=timeout, data=data)


# --- 1. the client waits 90 s -----------------------------------------------------

class TheClientWaitsNinetySeconds(unittest.TestCase):
    def test_a_preview_waits_ninety_seconds(self):
        hass, _entry, backend, _c = setup(PreviewBackend())
        conn = run_ws(hass, "voice_preview", {"voice_id": "custom_1"})
        self.assertIsNone(conn.error)
        self.assertEqual(backend.timeouts["/voices/preview"], 90.0)
        self.assertEqual(api.VOICE_PREVIEW_TIMEOUT_S, 90.0)

    def test_every_other_voice_allowance_is_unchanged(self):
        self.assertEqual(api.VOICE_SELECT_TIMEOUT_S, 60.0)
        self.assertEqual(api.VOICE_SHIFTS_TIMEOUT_S, 150.0)
        self.assertEqual(api.VOICE_PROOF_TIMEOUT_S, 120.0)

    def test_the_test_line_wait_no_longer_promises_a_minute(self):
        wait = PANEL[PANEL.index('class="hint audition-wait"'):]
        wait = wait[:wait.index("</div>")]
        self.assertIn("On a slower computer this can take more than a minute.", wait)
        self.assertNotIn("up to a minute", wait)


@unittest.skipUnless(BACKEND_SRC is not None, CROSS_REPO)
class NinetyAgainstTheBackendsSeventyFive(unittest.TestCase):
    def test_the_client_outlasts_the_backend_preview_bound(self):
        import re
        src = (BACKEND_SRC / "voice_library.py").read_text()
        bound = float(re.search(r"^VOICE_ENGINE_PREVIEW_TIMEOUT_S = ([0-9.]+)",
                                src, re.M).group(1))
        self.assertEqual(bound, 75.0)
        self.assertGreater(api.VOICE_PREVIEW_TIMEOUT_S, bound)


# --- 2. slow is not unreachable ---------------------------------------------------

BACKEND_SLOW = ("The ParlorWave Voice Engine took longer than 75 seconds to speak "
                "that line, so the preview was stopped. It may just be slow: on a "
                "slower computer a voice engine can need this long. Try again in a "
                "moment, or try a shorter line.")


def raises(exc):
    def answer():
        raise exc
    return answer


class ConnectionTimeoutError(TimeoutError):
    """aiohttp's name for a CONNECT that timed out (the service not reached)."""


class SlowIsNotUnreachable(unittest.TestCase):
    def preview(self, answer):
        backend = PreviewBackend()
        backend.preview = answer
        hass, _entry, _backend, _c = setup(backend)
        return run_ws(hass, "voice_preview", {"voice_id": "custom_1"}).error

    def test_the_backends_slow_answer_is_shown_in_its_own_words(self):
        error = self.preview(lambda: _Binary(504, {"detail": {
            "code": "voice_engine_slow", "message": BACKEND_SLOW}}))
        self.assertEqual(error, ("backend", BACKEND_SLOW))

    def test_a_client_that_gave_up_waiting_says_the_preview_took_too_long(self):
        for label, exc in (("asyncio", asyncio.TimeoutError()),
                           ("builtin", TimeoutError("read timed out"))):
            with self.subTest(label):
                code, message = self.preview(raises(exc))
                self.assertEqual(code, "backend")
                for wrong in ("unreachable", "radio.example", "5005", "http"):
                    self.assertNotIn(wrong, message)
                self.assertTrue(message.startswith(
                    "ParlorWave Radio did not finish the preview within 90 seconds, "
                    "so it was stopped."), message)
                self.assertIn("The voice engine may just be slow", message)
                self.assertEqual(message, api.PREVIEW_SLOW_MESSAGE)

    def test_a_service_that_cannot_be_reached_keeps_its_words(self):
        for label, exc in (("refused", ConnectionRefusedError("refused")),
                           ("connect timed out", ConnectionTimeoutError("connect"))):
            with self.subTest(label):
                _code, message = self.preview(raises(exc))
                self.assertIn("unreachable", message)
                self.assertNotIn("did not finish the preview", message)

    def test_the_slow_answer_carries_its_code_for_a_caller(self):
        backend = PreviewBackend()
        backend.preview = raises(asyncio.TimeoutError())
        _hass, _entry, _backend, c = setup(backend)
        with self.assertRaises(api.RadioServiceError) as ctx:
            asyncio.run(c.client.voice_preview("custom_1"))
        self.assertEqual(getattr(ctx.exception, "code", None), "voice_engine_slow")
        self.assertIsInstance(ctx.exception, api.VoiceEngineError)

    def test_no_other_voice_call_changes_its_words(self):
        """Narrow by decision: only the preview says slow. A selection whose
        client gave up is still the connection error it was."""
        backend = PreviewBackend()
        _hass, _entry, _backend, c = setup(backend)

        async def stuck(*_a, **_k):
            raise asyncio.TimeoutError()
        backend.request = stuck
        with self.assertRaises(api.RadioServiceConnectionError) as ctx:
            asyncio.run(c.client.voices_select("custom_1"))
        self.assertNotIsInstance(ctx.exception, api.VoiceEngineError)
        self.assertIn("unreachable", str(ctx.exception))


if __name__ == "__main__":
    unittest.main()
