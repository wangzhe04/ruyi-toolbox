"""Ruyi HyperLink v1. A window is one decoder input, or several neighbours in very long recordings; never a word alignment."""

from __future__ import annotations

import hashlib
import re

from .audio import AudioBuffer

SCHEMA = "ruyi.hyperlink.v1"
MAX_WINDOWS = 128


def _item(kind: str, role: str, content: bytes) -> dict:
    return {"type": kind, "role": role, "sha256": hashlib.sha256(content).hexdigest(),
            "bytes": len(content)}


def _timeline(pcm: AudioBuffer, windows: list, text: bytes) -> dict:
    def ms(samples: int) -> int:
        return (samples * 1000 + pcm.sample_rate // 2) // pcm.sample_rate

    unavailable = {"unit": "ms", "precision": "unavailable",
                   "durationMs": ms(len(pcm.samples)), "segments": []}
    if not isinstance(windows, (list, tuple)) or not windows or len(windows) > MAX_WINDOWS:
        return unavailable
    segments = []
    samples = offset = 0
    for window in windows:
        if (not isinstance(window, (list, tuple)) or len(window) != 3
                or not all(type(value) is int for value in window)):
            return unavailable
        size, start, end = window
        stop = samples + size
        # A partial final window shorter than 1 ms must not become a zero-width event.
        if (stop > len(pcm.samples) or ms(stop) <= ms(samples)
                or start < offset or end < start or end > len(text)
                or text[offset:start] not in (b"", b" ")
                or (end < len(text) and text[end] & 0xC0 == 0x80)):
            return unavailable
        segments.append({"startMs": ms(samples), "endMs": ms(stop),
                         "startByte": start, "endByte": end})
        samples, offset = stop, end
    if samples != len(pcm.samples) or offset != len(text):
        return unavailable
    return {**unavailable, "precision": "chunk", "segments": segments}


def receipt(audio: bytes, pcm: AudioBuffer, result: dict) -> dict:
    text = result.get("text", "").encode("utf-8")
    timeline = _timeline(pcm, result.get("windows", []), text)
    meta = {
        "schema": SCHEMA, "profile": "asr",
        "sources": [_item("audio", "source", audio)],
        "artifacts": [_item("transcript", "master", text)],
        "timeline": timeline,
        "checks": [
            {"name": "chunk_coverage", "status": "passed" if timeline["segments"] else "not_checked"},
            {"name": "word_alignment", "status": "not_checked"},
        ],
    }
    model = result.get("resolvedModel")
    if isinstance(model, str) and re.fullmatch(r"qwen3-asr-[0-9]+(?:\.[0-9]+)?b", model):
        meta["resolvedModel"] = model
    return meta
