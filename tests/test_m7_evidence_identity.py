"""Capture/evidence identity regressions for M7-P2.

The identity of an observation is the tuple
``(session_id, capture_frame_id, event_stream_sha256)``.  These tests cover the
cases that are easy to get wrong offline: a frame id alone is not enough,
and an unknown identity cannot match an observation.
"""

from __future__ import annotations

import unittest

from automation import gfx_independent_replay

CAPTURE = {
    "session_id": "session-a",
    "capture_frame_id": 1,
    "event_stream_sha256": "a" * 64,
}
OTHER_SESSION_SAME_FRAME = dict(
    CAPTURE, session_id="session-b", event_stream_sha256="b" * 64)


class CaptureIdentityTupleTests(unittest.TestCase):
    def test_same_frame_id_in_another_session_is_a_different_capture(self):
        self.assertNotEqual(
            gfx_independent_replay.capture_identity(CAPTURE, {}),
            gfx_independent_replay.capture_identity(
                OTHER_SESSION_SAME_FRAME, {}))

    def test_missing_identity_is_unknown_not_a_wildcard(self):
        partial = gfx_independent_replay.capture_identity(
            {"session_id": "session-a", "capture_frame_id": 1}, {})
        self.assertIsNotNone(partial)
        self.assertIsNone(gfx_independent_replay._capture_key(partial))

    def test_seal_identity_is_not_mixed_with_a_different_trace(self):
        identity = gfx_independent_replay.capture_identity(
            {**CAPTURE, "reference_sha256": "c" * 64},
            {"present_index": 9,
             "frame": {"reference_sha256": "d" * 64}})
        self.assertEqual(identity["event_stream_sha256"], "a" * 64)
        self.assertEqual(identity["reference_sha256"], "c" * 64)



if __name__ == "__main__":
    unittest.main()
