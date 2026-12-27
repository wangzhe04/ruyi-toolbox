import io
import wave

import pytest

from ruyi_asr_stream.audio import decode_wav_to_mono16k as decode


@pytest.mark.parametrize("received", [0, 1, 4000, 4001, 32 * 16000 * 4])
def test_short_stereo_wav(received):
    data = io.BytesIO()
    with wave.open(data, "wb") as writer:
        writer.setparams((2, 2, 16000, 0, "NONE", ""))
        writer.writeframes(bytes(33 * 16000 * 4))
    with pytest.raises(ValueError, match="Incomplete recording"):
        decode(data.getvalue()[:44 + received])
    assert len(decode(data.getvalue()).samples) == 33 * 16000
