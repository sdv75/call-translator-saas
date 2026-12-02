"""Server-side PCM detector and billing bridge (not yet connected to HTTP).

Only the audio ingress may assign start_ms on the shared call timeline. Client
claims of speech or billable duration must never reach this module.
"""

from collections import deque

import webrtcvad

from .accounting import Accounting, CallRejected

FRAME_MS = 20
SAMPLE_RATE = 16000
FRAME_BYTES = SAMPLE_RATE * FRAME_MS // 1000 * 2
SILENCE_TIMEOUT_MS = 300000


class AudioGate:
    """Gates silent frames from STT while preserving pre-roll and post-roll."""

    def __init__(self, *, pre_roll_frames=20, post_roll_frames=80,
                 keepalive_frames=200, probe_frames=450, detector_factory=None):
        self.pre_roll = deque(maxlen=pre_roll_frames)
        self.post_roll_frames = post_roll_frames
        self.keepalive_frames = keepalive_frames
        self.probe_frames = probe_frames
        self.detector = (detector_factory or (lambda: webrtcvad.Vad(1)))()
        self.hangover = post_roll_frames
        self.paused_frames = 0

    def process(self, pcm: bytes):
        if not isinstance(pcm, bytes) or len(pcm) != FRAME_BYTES:
            raise ValueError('Expected one 20ms mono PCM16 frame at 16kHz')
        if self.detector.is_speech(pcm, SAMPLE_RATE):
            if self.hangover > 0:
                self.hangover = self.post_roll_frames
                self.paused_frames = 0
                return [pcm], False
            frames = list(self.pre_roll) + [pcm]
            self.pre_roll.clear()
            self.hangover = self.post_roll_frames
            self.paused_frames = 0
            return frames, False
        if self.hangover > 0:
            self.hangover -= 1
            return [pcm], False
        self.paused_frames += 1
        self.pre_roll.append(pcm)
        if self.probe_frames and self.paused_frames % self.probe_frames == 0:
            return [pcm], False
        if self.keepalive_frames and self.paused_frames % self.keepalive_frames == 0:
            return [], True
        return [], False


class SpeechMeter:
    def __init__(self, store: Accounting, call: str, *, detector_factory=None, flush_interval_ms: int = 0):
        self.store = store
        self.call = call
        factory = detector_factory or (lambda: webrtcvad.Vad(2))
        self.detectors = {direction: factory() for direction in ('incoming', 'outgoing')}
        self.ends = {'incoming': 0, 'outgoing': 0}
        self.last_speech_ms = 0
        self.flush_interval_ms = flush_interval_ms
        self._intervals = []
        self._total_speech_ms = 0
        self._pending_ms = 0
        self.active = True

    def _merge_interval(self, start_ms: int, end_ms: int) -> int:
        # Merge [start_ms, end_ms] in memory without hitting SQLite every 20 ms.
        merged = []
        inserted = False
        for s, e in self._intervals:
            if not inserted and start_ms <= s:
                merged.append([start_ms, end_ms])
                inserted = True
            merged.append([s, e])
        if not inserted:
            merged.append([start_ms, end_ms])
        coalesced = []
        for s, e in merged:
            if coalesced and s <= coalesced[-1][1]:
                coalesced[-1][1] = max(e, coalesced[-1][1])
            else:
                coalesced.append([s, e])
        self._intervals = [tuple(pair) for pair in coalesced]
        new_total = sum(e - s for s, e in self._intervals)
        delta = new_total - self._total_speech_ms
        self._total_speech_ms = new_total
        return delta

    def flush(self) -> int:
        if not self._pending_ms:
            return 0
        pending = self._pending_ms
        self._pending_ms = 0
        charged = self.store.charge_speech(self.call, pending)
        row = self.store.db.execute('SELECT state FROM calls WHERE id=?', (self.call,)).fetchone()
        self.active = row is not None and row[0] == 'active'
        return charged

    def push(self, direction: str, pcm: bytes, start_ms: int):
        if direction not in self.detectors or not isinstance(pcm, bytes) or len(pcm) != FRAME_BYTES:
            raise ValueError('Expected one 20ms mono PCM16 frame at 16kHz')
        if type(start_ms) is not int or start_ms < self.ends[direction]:
            raise ValueError('Audio timeline must be monotonic per direction')
        if not self.active:
            raise CallRejected('call_stopped')
        end_ms = start_ms + FRAME_MS
        speech = self.detectors[direction].is_speech(pcm, SAMPLE_RATE)
        charged = 0
        if speech:
            self.last_speech_ms = max(self.last_speech_ms, end_ms)
            delta = self._merge_interval(start_ms, end_ms)
            self._pending_ms += delta
            if self._pending_ms >= self.flush_interval_ms:
                charged = self.flush()
        elif self.flush_interval_ms == 0:
            row = self.store.db.execute('SELECT state FROM calls WHERE id=?', (self.call,)).fetchone()
            if row is None or row[0] != 'active':
                self.active = False
                raise CallRejected('call_stopped')
        self.ends[direction] = end_ms
        # Caller must independently forward the ORIGINAL frame to STT, including
        # silence. This result is billing metadata, never a replacement payload.
        return {'speech': speech, 'charged_ms': charged}

    def check_silence_timeout(self, now_ms: int):
        if type(now_ms) is not int or now_ms < 0:
            raise ValueError('Invalid server clock')
        # AudioClock admits a bounded lead for buffered/jittered PCM frames.
        # A future frame end means no silence yet, not a protocol violation.
        # The ingress clock independently enforces the realtime allowance.
        if now_ms-self.last_speech_ms >= SILENCE_TIMEOUT_MS:
            self.store.stop(self.call, 'silence_timeout')
            return True
        return False
