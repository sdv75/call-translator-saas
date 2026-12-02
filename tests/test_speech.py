import tempfile
import unittest
from pathlib import Path

from server.accounting import Accounting
from server.speech import AudioGate, FRAME_BYTES, SpeechMeter


class SpeechTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.store = Accounting(Path(self.temp.name)/'db.sqlite3')
        self.account = self.store.register('sub')
        self.call = self.store.start(self.account)

    def tearDown(self):
        self.store.close()
        self.temp.cleanup()

    def test_real_detector_silence_is_free_and_timeout_releases(self):
        meter = SpeechMeter(self.store, self.call)
        for start in range(0, 2000, 20):
            for direction in ('incoming', 'outgoing'):
                self.assertEqual(meter.push(direction, bytes(FRAME_BYTES), start), {'speech': False, 'charged_ms': 0})
        self.assertFalse(meter.check_silence_timeout(299999))
        self.assertTrue(meter.check_silence_timeout(300000))
        self.assertEqual(self.store.balance(self.account), 300000)

    def test_meter_unions_direction_frames_without_billing_silence(self):
        class Detector:
            def is_speech(self, pcm, rate):
                return pcm[0] != 0
        meter = SpeechMeter(self.store, self.call, detector_factory=Detector)
        spoken = b'\x01'+bytes(FRAME_BYTES-1)
        self.assertEqual(meter.push('incoming', spoken, 0)['charged_ms'], 20)
        self.assertEqual(meter.push('outgoing', spoken, 0)['charged_ms'], 0)
        self.assertEqual(meter.push('incoming', bytes(FRAME_BYTES), 20)['charged_ms'], 0)
        self.assertEqual(meter.push('outgoing', spoken, 30)['charged_ms'], 20)
        with self.assertRaises(ValueError):
            meter.push('outgoing', spoken, 20)
        self.store.stop(self.call)
        self.assertEqual(self.store.balance(self.account), 299960)

    def test_rejects_wrong_pcm_without_charging(self):
        meter = SpeechMeter(self.store, self.call)
        for pcm in (b'', bytes(10), bytes(FRAME_BYTES*2)):
            with self.assertRaises(ValueError):
                meter.push('incoming', pcm, 0)
        self.store.stop(self.call)
        self.assertEqual(self.store.balance(self.account), 300000)

    def test_silence_watchdog_accepts_bounded_audio_clock_lead(self):
        class Detector:
            def is_speech(self, pcm, rate):
                return True
        meter = SpeechMeter(self.store, self.call, detector_factory=Detector)
        # AudioClock accepts frames ending up to 200 ms ahead of arrival.
        meter.push('incoming', bytes(FRAME_BYTES), 1000)
        self.assertFalse(meter.check_silence_timeout(900))
        self.assertFalse(meter.check_silence_timeout(301019))
        self.assertTrue(meter.check_silence_timeout(301020))
        with self.assertRaises(ValueError):
            meter.check_silence_timeout(-1)

    def test_audio_gate_pre_roll_post_roll_keepalive_and_probe(self):
        class Detector:
            def is_speech(self, pcm, rate):
                return pcm[0] != 0

        def frame(marker):
            return bytes([marker]) + bytes(FRAME_BYTES - 1)

        gate = AudioGate(pre_roll_frames=3, post_roll_frames=4, keepalive_frames=5, probe_frames=8,
                         detector_factory=Detector)
        # Initial 4 warmup frames pass through.
        for i in range(4):
            self.assertEqual(gate.process(frame(0)), ([frame(0)], False))
        # Paused silence: keepalive at 5th paused frame, probe at 8th paused frame.
        sent = []
        keepalives = 0
        for idx in range(1, 10):
            # Distinct byte in second position to verify exact pre-roll order.
            f = bytes([0, idx]) + bytes(FRAME_BYTES - 2)
            frames, ka = gate.process(f)
            sent.extend(frames)
            keepalives += int(ka)
        self.assertEqual(keepalives, 1)
        self.assertEqual(len(sent), 1)  # 1 probe frame at paused_frames == 8
        # Speech resumes: flushes 3 pre-roll frames (idx 7, 8, 9) + speech frame.
        speech_frame = frame(1)
        flushed, ka = gate.process(speech_frame)
        self.assertFalse(ka)
        self.assertEqual([f[1] for f in flushed[:-1]], [7, 8, 9])
        self.assertEqual(flushed[-1], speech_frame)
        # Post-roll sends 4 trailing frames then pauses again.
        for _ in range(4):
            self.assertEqual(gate.process(frame(0)), ([frame(0)], False))
        self.assertEqual(gate.process(frame(0)), ([], False))

    def test_batched_speech_meter_merges_overlap_and_flushes_at_interval(self):
        class Detector:
            def is_speech(self, pcm, rate):
                return pcm[0] != 0

        meter = SpeechMeter(self.store, self.call, detector_factory=Detector, flush_interval_ms=60)
        spoken = b'\x01' + bytes(FRAME_BYTES - 1)
        # Frame 1 (0..20ms) on both directions -> 20ms merged, buffered.
        self.assertEqual(meter.push('incoming', spoken, 0)['charged_ms'], 0)
        self.assertEqual(meter.push('outgoing', spoken, 0)['charged_ms'], 0)
        # Frame 2 (20..40ms) -> 40ms total, still buffered.
        self.assertEqual(meter.push('incoming', spoken, 20)['charged_ms'], 0)
        self.assertEqual(self.store.balance(self.account), 295000)  # only 5000ms reserve taken
        # Frame 3 (40..60ms) -> hits 60ms threshold and flushes.
        self.assertEqual(meter.push('incoming', spoken, 40)['charged_ms'], 60)
        # Frame 4 (60..80ms) -> buffered, then flushed manually.
        self.assertEqual(meter.push('outgoing', spoken, 60)['charged_ms'], 0)
        self.assertEqual(meter.flush(), 20)
        self.store.stop(self.call)
        self.assertEqual(self.store.balance(self.account), 299920)
