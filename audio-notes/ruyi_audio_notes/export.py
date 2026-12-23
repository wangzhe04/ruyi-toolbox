"""把转好的句子写成文字、JSON、SRT 和 VTT。同样的输入写出逐字节相同的文件，断电后重写一遍也一样。"""
from __future__ import annotations

import json
from pathlib import Path

PART_MIN, PART_MAX = 15 * 60_000, 20 * 60_000
SPANS = 1000   # 工作台一份时间轴最多收 1024 段


def clock(ms: int, mark: str = "") -> str:
    """00:00:00；给了 mark 就带毫秒。"""
    ms = int(ms)
    text = "%02d:%02d:%02d" % (ms // 3600000, ms // 60000 % 60, ms // 1000 % 60)
    return text + "%s%03d" % (mark, ms % 1000) if mark else text


def split(rows: list[dict], duration: int) -> list[tuple[int, int, list[dict]]]:
    """按 15 到 20 分钟分卷，切在这五分钟里最长的一段停顿中间。回 (从, 到, 句子)。"""
    parts, start, rest = [], 0, list(rows)
    while duration - start > PART_MAX:
        best = None
        for i in range(len(rest)):
            quiet_from = rest[i]["endMs"]
            quiet_to = rest[i + 1]["startMs"] if i + 1 < len(rest) else duration
            cut = min(max((quiet_from + quiet_to) // 2, start + PART_MIN), start + PART_MAX)
            if quiet_from <= cut <= quiet_to and (best is None or quiet_to - quiet_from > best[0]):
                best = (quiet_to - quiet_from, cut)
        if best is None:   # 这五分钟里一直在说，或者一句话也没有
            inside = [r for r in rest if r["endMs"] <= start + PART_MAX]
            cut = inside[-1]["endMs"] if inside and inside[-1]["endMs"] > start + PART_MIN else start + PART_MAX
        else:
            cut = best[1]
        parts.append((start, cut, [r for r in rest if r["startMs"] < cut]))
        rest = [r for r in rest if r["startMs"] >= cut]
        start = cut
    return parts + [(start, duration, rest)]


def spans(rows: list[dict]) -> list[dict]:
    """给时间轴用的区间。超过上限就从最短的停顿开始合并。"""
    out = [[r["startMs"], r["endMs"]] for r in rows]
    if len(out) > SPANS:
        gaps = sorted(range(1, len(out)), key=lambda i: (out[i][0] - out[i - 1][1], i))[:len(out) - SPANS]
        joined, close = [], set(gaps)
        for i, row in enumerate(out):
            if i in close:
                joined[-1][1] = row[1]
            else:
                joined.append(row)
        out = joined
    return [{"startMs": a, "endMs": b} for a, b in out]


def wrap(text: str, width: int = 24) -> str:
    """字幕换行：中文按字数，英文不拆开单词。"""
    lines, line = [], ""
    pieces, word = [], ""
    for ch in text:
        if ch.isascii() and not ch.isspace():
            word += ch
            continue
        if word:
            pieces.append(word)
            word = ""
        pieces.append(ch)
    pieces += [word] if word else []
    room = lambda s: sum(1 if c.isascii() else 2 for c in s)  # noqa: E731
    for piece in pieces:
        if line and room(line + piece) > 2 * width and not (len(piece) == 1 and piece in "，。！？、；：,.!?"):
            lines.append(line.strip())
            line = ""
        line += piece
    return "\n".join(x for x in lines + [line.strip()] if x)


def text_of(rows: list[dict]) -> str:
    return "".join("[%s] %s\n" % (clock(r["startMs"]), r["text"]) for r in rows)


def srt(rows: list[dict]) -> str:
    return "".join("%d\n%s --> %s\n%s\n\n" % (i, clock(r["startMs"], ","), clock(r["endMs"], ","), wrap(r["text"])) for i, r in enumerate(rows, 1))


def vtt(rows: list[dict]) -> str:
    safe = lambda s: s.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")  # noqa: E731
    return "WEBVTT\n\n" + "".join("%s --> %s\n%s\n\n" % (clock(r["startMs"], "."), clock(r["endMs"], "."), safe(wrap(r["text"]))) for r in rows)


def documents(rows: list[dict], duration: int, about: dict) -> list[dict]:
    """要写的全部文件：{file, role, type, name, startMs?, durationMs?, data}。第一份是主件。"""
    parts = split(rows, duration)
    head = {"schema": "ruyi.audio-notes.v1", **about, "durationMs": duration, "timing": "segment",
            "notes": ["时间是每一句开始和结束的大致时间，不是逐字时间。", "没有区分说话人。", "文字由本机模型生成，没有人工核对。"]}
    whole = "" if len(parts) == 1 else None
    out = []

    def add(file, role, kind, name, data, span=None):
        out.append({"file": file, "role": role, "type": kind, "name": name, "data": data.encode("utf-8"),
                    **({"startMs": span[0], "durationMs": span[1] - span[0]} if span else {})})
    title = lambda i, p: "第 %d 部分 %s–%s" % (i, clock(p[0]), clock(p[1]))  # noqa: E731
    body = text_of(rows) if whole == "" else "\n".join("== %s ==\n\n%s" % (title(i, p), text_of(p[2])) for i, p in enumerate(parts, 1))
    add("transcript.txt", "master", "text.transcript", "全文", body or "（没有听到人声）\n")
    add("transcript.json", "data", "data.transcript", "全文（数据）", json.dumps({**head, "segments": rows}, ensure_ascii=False, indent=1) + "\n")
    add("transcript.srt", "subtitle", "text.srt", "字幕 SRT", srt(rows))
    add("transcript.vtt", "subtitle", "text.vtt", "字幕 VTT", vtt(rows))
    if len(parts) > 1:
        for i, (a, b, mine) in enumerate(parts, 1):
            stem, name = "part-%02d" % i, title(i, (a, b))
            add(stem + ".txt", "part", "text.part", name, text_of(mine), (a, b))
            add(stem + ".json", "part", "data.part", name + "（数据）", json.dumps({**head, "part": i, "startMs": a, "endMs": b, "segments": mine}, ensure_ascii=False, indent=1) + "\n", (a, b))
            add(stem + ".srt", "part", "text.srt", name + " SRT", srt(mine), (a, b))
            add(stem + ".vtt", "part", "text.vtt", name + " VTT", vtt(mine), (a, b))
    return [d for d in out if d["data"]]


def save(folder: Path, docs: list[dict]) -> list[dict]:
    """写到 folder，回每个文件的说明（不含内容）。"""
    import hashlib
    import os
    rows = []
    for d in docs:
        with open(folder / d["file"], "wb") as fh:
            fh.write(d["data"])
            fh.flush()
            os.fsync(fh.fileno())
        rows.append({**{k: v for k, v in d.items() if k != "data"}, "bytes": len(d["data"]), "sha256": hashlib.sha256(d["data"]).hexdigest()})
    return rows
