import io
import wave

import pytest

from ruyi_asr_stream.audio import IncompleteAudio, decode_wav_to_mono16k as decode


@pytest.mark.parametrize("received", [0, 1, 4001, 32 * 16000 * 4])
def test_short_stereo_wav(received):
    data = io.BytesIO()
    with wave.open(data, "wb") as writer:
        writer.setparams((2, 2, 16000, 0, "NONE", ""))
        writer.writeframes(bytes(33 * 16000 * 4))
    with pytest.raises(IncompleteAudio) as caught:
        decode(data.getvalue()[:44 + received])
    partial = caught.value.partial
    if received == 4001:
        assert len(partial.samples) == 1000
    else:
        assert partial is None
