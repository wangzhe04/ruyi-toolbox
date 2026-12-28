import io
import struct
import wave

import numpy as np
import pytest

from ruyi_asr_shim import audio
from ruyi_asr_shim.audio import IncompleteAudio, decode_to_mono16k as decode

from .test_server import ServerFixture


@pytest.mark.parametrize("received", [0, 1, 4000, 4001, 32 * 16000 * 4])
def test_short_stereo_wav(received):
    data = io.BytesIO()
    with wave.open(data, "wb") as writer:
        writer.setparams((2, 2, 16000, 0, "NONE", ""))
        writer.writeframes(bytes(33 * 16000 * 4))
    with pytest.raises(ValueError, match="Incomplete recording"):
        decode(data.getvalue()[:44 + received])
    assert len(decode(data.getvalue()).samples) == 33 * 16000


def _chunk(tag, payload):
    return tag + len(payload).to_bytes(4, "little") + payload + (b"\x00" if len(payload) & 1 else b"")


def _fmt(tag, channels=2, width=4):
    sr = 16000
    block = channels * width
    return struct.pack("<HHIIHH", tag, channels, sr, sr * block, block, width * 8)


def _ext_fmt(subformat, channels=2, width=4):
    sr = 16000
    block = channels * width
    bits = width * 8
    guid = struct.pack("<I", subformat) + bytes.fromhex("00001000800000aa00389b71")
    head = struct.pack("<HHIIHHHHI", 0xFFFE, channels, sr, sr * block, block, bits, 22, bits,
                       0x3 if channels == 2 else 0x1)
    return head + guid


def _wav(fmt, pcm, before=(), after=()):
    head = _chunk(b"fmt ", fmt) + b"".join(_chunk(t, p) for t, p in before)
    pos = 12 + len(head)
    body = b"WAVE" + head + _chunk(b"data", pcm) + b"".join(_chunk(t, p) for t, p in after)
    return b"RIFF" + len(body).to_bytes(4, "little") + body, pos


def _formats():
    return {
        "pcm": (_fmt(1, width=2), 2),
        "float": (_fmt(3, width=4), 4),
        "ext_pcm": (_ext_fmt(1, width=2), 2),
        "ext_float": (_ext_fmt(3, width=4), 4),
    }


@pytest.mark.parametrize("received", [0, 1, 64000, 128000])
def test_short_float_wav(received):
    pcm = np.zeros(2 * 16000 * 2, dtype="<f4").tobytes()
    wav, pos = _wav(_fmt(3, channels=2, width=4), pcm)
    with pytest.raises(IncompleteAudio, match="Incomplete recording"):
        decode(wav[:pos + 8 + received])
    assert len(decode(wav).samples) == 2 * 16000


@pytest.mark.parametrize("kind", ["pcm", "float", "ext_pcm", "ext_float"])
@pytest.mark.parametrize("force_soundfile", [False, True])
def test_short_wav_on_every_decoder_path(monkeypatch, kind, force_soundfile):
    if force_soundfile:
        def no_stdlib(data):
            raise wave.Error("force soundfile")

        monkeypatch.setattr(audio, "_decode_wav_stdlib", no_stdlib)
    fmt, width = _formats()[kind]
    pcm = bytes(16000 * 2 * width)  # 1 s 双声道
    wav, pos = _wav(fmt, pcm, before=[(b"JUNK", b"abc")], after=[(b"LIST", b"tail")])
    with pytest.raises(IncompleteAudio, match="Incomplete recording"):
        decode(wav[:pos + 8 + len(pcm) // 2])
    assert len(decode(wav).samples) == 16000


@pytest.mark.parametrize("kind", ["pcm", "float", "ext_pcm", "ext_float"])
@pytest.mark.parametrize("size", [0, 0xFFFFFFFF])
@pytest.mark.parametrize("patch_riff", [False, True])
def test_streaming_size_is_not_incomplete(kind, patch_riff, size):
    # 流式录音在头里写 0 或 0xFFFFFFFF，不代表文件被截断。
    fmt, width = _formats()[kind]
    pcm = bytes(16000 * 2 * width)
    wav, pos = _wav(fmt, pcm)
    raw = bytearray(wav)
    raw[pos + 4:pos + 8] = size.to_bytes(4, "little")
    if patch_riff:
        raw[4:8] = size.to_bytes(4, "little")
    assert len(decode(bytes(raw)).samples) == 16000


def test_empty_data_with_trailing_metadata_is_rejected():
    # 空 data 块后面的 LIST/INFO/ICMT 注释不是声音：LIST 块共 32000 字节，误当 PCM 正好是 16000 个采样。
    payload = b"INFO" + _chunk(b"ICMT", b"x" * 31980)
    wav, _ = _wav(_fmt(1, channels=1, width=2), b"", after=[(b"LIST", payload)])
    with pytest.raises(ValueError):
        decode(wav)
    with ServerFixture(text="不该转写") as s:
        status, _, body = s.transcribe(audio=wav, headers={"X-Ruyi-HyperLink": "1"})
        assert status == 400
        assert "text" not in body
        assert "rlink" not in body
        assert s.rec.calls == 0
        assert s.rec.loads == 0


def test_odd_data_size_with_pad_and_extra_chunks():
    pcm = np.full(1001, 200, dtype=np.uint8).tobytes()  # 奇数长度 data 块
    wav, pos = _wav(_fmt(1, channels=1, width=1), pcm,
                    before=[(b"JUNK", b"12345")], after=[(b"LIST", b"xyz")])
    assert len(decode(wav).samples) == 1001
    # data 本身完整，只是后面的块没读完，不算 data 不完整。
    assert len(decode(wav[:pos + 8 + len(pcm) + 6]).samples) == 1001
    with pytest.raises(IncompleteAudio, match="Incomplete recording"):
        decode(wav[:pos + 8 + len(pcm) - 1])


def test_server_refuses_short_float_wav():
    pcm = np.zeros(2 * 16000 * 2, dtype="<f4").tobytes()
    wav, pos = _wav(_fmt(3, channels=2, width=4), pcm)
    cut = wav[:pos + 8 + len(pcm) // 2]
    with ServerFixture(text="前半段") as s:
        status, _, body = s.transcribe(audio=cut, headers={"X-Ruyi-HyperLink": "1"})
        assert status == 400
        assert body["error"]["type"] == "incomplete_audio"
        assert "text" not in body
        assert "rlink" not in body
        assert s.rec.calls == 0


@pytest.mark.parametrize("extra", [1, 2, 3])
def test_a_size_that_ends_inside_a_frame_is_incomplete(extra):
    pcm = bytes(16000 * 4 + extra)  # 双声道 16 位：一帧 4 字节，末尾多出半帧
    wav, _ = _wav(_fmt(1, channels=2, width=2), pcm)
    with pytest.raises(IncompleteAudio, match="Incomplete recording"):
        decode(wav)


def test_streamed_sound_that_looks_like_a_chunk_is_still_sound():
    # 头几个采样碰巧排成「AAAA + 正好到结尾的长度」：流式录音（长度写 0）不能因此被当成空的。
    pcm = b"AAAA" + (64000 - 8).to_bytes(4, "little") + bytes(64000 - 8)
    wav, pos = _wav(_fmt(1, channels=2, width=2), pcm)
    raw = bytearray(wav)
    raw[pos + 4:pos + 8] = bytes(4)
    assert len(decode(bytes(raw)).samples) == 16000
