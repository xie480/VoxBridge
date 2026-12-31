"""串行执行本地合成，按实际 PCM 帧拼接并导出字幕。"""

import hashlib
import json
import re
import shutil
import subprocess
import time
import threading
import wave
from pathlib import Path
from . import store as s

MAX_CHARS = 64
MAX_PAUSE = 60000
DEFAULT_TIMEOUT = 180
MIN_FREE = 5600
MAX_USE = 80


def split(text):
    """将口播稿按句切分，保持连续英文和数字，超长词交由用户调整。"""
    tokens = re.findall(r"[A-Za-z0-9]+(?:[.,:/_-][A-Za-z0-9]+)*|.", text, re.S)
    parts = []
    buf = ""
    for token in tokens:
        s.check(len(token) <= MAX_CHARS, "long_token")
        if len(buf) + len(token) > MAX_CHARS:
            if buf.strip():
                parts.append(buf.strip())
            buf = ""
        buf += token
        if token in "。！？；\n" or (len(buf) > MAX_CHARS // 2 and token in "，, "):
            if buf.strip():
                parts.append(buf.strip())
            buf = ""
    if buf.strip():
        parts.append(buf.strip())
    s.check(parts, "empty_text")
    return parts


def run(cmd, flag, timeout, cwd):
    """运行参数数组并轮询取消信号，仅停止由本调用持有的子进程。"""
    deadline = time.monotonic() + timeout
    inference = Path(cmd[0]).name == "voxcpm2-cli.exe"
    offloaded = threading.Event()

    def inspect(stream):
        """持续排空运行日志，仅保留 GPU 卸载证据，丢弃文本和路径。"""
        for line in stream:
            if re.search(rb"offloaded [1-9][0-9]*/[0-9]+ layers to GPU", line):
                offloaded.set()

    with subprocess.Popen(
        cmd,
        cwd=cwd,
        stdout=subprocess.PIPE if inference else subprocess.DEVNULL,
        stderr=subprocess.STDOUT,
        stdin=subprocess.DEVNULL,
    ) as proc:
        if inference:
            reader = threading.Thread(target=inspect, args=(proc.stdout,))
            reader.start()
        try:
            while proc.poll() is None:
                s.check(not flag.exists(), "cancelled")
                s.check(time.monotonic() < deadline, "timeout")
                time.sleep(0.1)
            s.check(proc.returncode == 0, "backend_failed")
        finally:
            if proc.poll() is None:
                proc.kill()
                proc.wait()
            if inference:
                reader.join()
        if inference:
            s.check(offloaded.is_set(), "gpu_unverified")


def join(files, dest):
    """流式写入同采样率的音频和指定毫秒静音，返回实际边界。"""
    cursor = 0
    bounds = []
    with wave.open(str(dest), "wb") as out:
        for path, pause in files:
            with wave.open(str(path)) as src:
                if not bounds:
                    out.setparams(src.getparams())
                hz = out.getframerate()
                s.check(src.getframerate() == hz, "rate_mismatch")
                end = cursor + src.getnframes()
                bounds.append((cursor, end, hz))
                out.writeframesraw(src.readframes(src.getnframes()))
                silence = round(hz * pause / 1000)
                out.writeframesraw(bytes(silence * 2))
                cursor = end + silence
    return bounds


def stamp(ms, kind):
    """把毫秒转为给定字幕格式的时间码。"""
    sec, frac = divmod(ms, 1000)
    sep = "," if kind == "srt" else "."
    return f"{sec // 3600:02}:{sec // 60 % 60:02}:{sec % 60:02}{sep}{frac:03}"


def media(path):
    """返回已验证 WAV 的实测元数据。"""
    n, hz = s.audio(path)
    return dict(
        path=str(path),
        frames=n,
        hz=hz,
        seconds=n / hz,
        bytes=path.stat().st_size,
        sha256=s.digest(path),
    )


def convert(src, dest, filters, flag):
    """用本机 FFmpeg 执行显式后处理或 MP3 编码。"""
    exe = shutil.which("ffmpeg.exe")
    s.check(exe, "missing_ffmpeg")
    args = [exe, "-nostdin", "-n", "-i", src]
    if filters:
        args += ["-af", ",".join(filters), "-ar", str(s.audio(src)[1])]
    run(args + [dest], flag, DEFAULT_TIMEOUT, dest.parent)
    if dest.suffix == ".mp3":
        run(
            [exe, "-v", "error", "-xerror", "-i", dest, "-f", "null", "-"],
            flag,
            DEFAULT_TIMEOUT,
            dest.parent,
        )


def available(flag):
    """最多等待十秒让上一进程释放显存和采样窗口，持续繁忙则返回错误。"""
    deadline = time.monotonic() + 10
    while True:
        s.check(not flag.exists(), "cancelled")
        state = s.gpu()
        if state["utilization"] < MAX_USE or time.monotonic() >= deadline:
            return state
        time.sleep(0.5)


def segment(row, spec, env, folder, flag, force):
    """按有效参数和素材摘要复用缓存，或生成经验证的独立 WAV。"""
    cfg, exe, models, versions, db = env
    key = row.get(
        "voice",
        spec.get("roles", {}).get(
            row.get("role"), spec.get("default_voice", "default")
        ),
    )
    if key == "default":
        key = db.get("default")
    voice = db["voices"].get(key)
    s.check(voice and voice["enabled"], "voice_unavailable")
    ref = s.reference(voice)
    s.check(all(voice[k] == v for k, v in ref.items()), "reference_changed")
    text = row.get(
        "spoken_text",
        re.sub(
            r"(?<![A-Za-z0-9_])Yilena(?![A-Za-z0-9_])",
            "伊蕾娜",
            row["text"],
            flags=re.I,
        ),
    )
    parts = split(text)
    style = row.get(
        "style", spec.get("style", voice.get("style", cfg.get("style", "")))
    )
    speed = row.get("speed", spec.get("speed", voice.get("speed", cfg.get("speed", 1))))
    s.check(0.5 <= speed <= 2 and len(style) <= 80, "invalid_control")
    filters = []
    if speed != 1:
        filters.append(f"atempo={speed}")
    if spec.get("normalize"):
        filters.append("loudnorm=I=-18:TP=-2:LRA=11")
    seed = row.get("seed", 42)
    s.check(type(seed) is int and 0 <= seed < 2**31, "invalid_seed")
    fingerprint = [
        2,
        versions,
        ref,
        key,
        parts,
        style,
        filters,
        seed,
        spec.get("output_format", "wav"),
    ]
    token = hashlib.sha256(json.dumps(fingerprint).encode()).hexdigest()
    cache = s.HOME / "cache"
    cached = cache / (token + ".wav")
    checksum = cached.with_suffix(".sha256")
    use = spec.get("cache", True)
    dest = folder / (s.ident(row.get("target", row["id"])) + ".wav")
    s.check(not dest.exists() and dest.stem != "merged", "duplicate_target")
    tmp = folder / ".segment.wav"
    hit = (
        use
        and not force
        and cached.exists()
        and checksum.exists()
        and s.digest(cached) == s.read(checksum)
    )
    samples = []
    if hit:
        shutil.copyfile(cached, tmp)
    else:
        files = []
        for i, part in enumerate(parts):
            state = available(flag)
            samples.append(state)
            s.check(
                state["free_mib"] >= cfg.get("min_free_mib", MIN_FREE)
                and state["utilization"] < MAX_USE,
                "gpu_busy",
            )
            piece = folder / f".piece{i}.wav"
            prompt = s.read(voice["transcript"]).strip()
            cmd = [
                exe,
                "-t",
                f"({style}){part}" if style else part,
                "--prompt-wav",
                voice["reference"],
                "--prompt-text",
                prompt,
                "--seed",
                str(seed),
                "--steps",
                "600",
                "-o",
                piece,
                *models,
            ]
            run(cmd, flag, cfg.get("timeout", DEFAULT_TIMEOUT), folder)
            s.audio(piece)
            files.append((piece, 0))
        raw = folder / ".raw.wav"
        join(files, raw if filters else tmp)
        if filters:
            convert(raw, tmp, filters, flag)
            raw.unlink()
        for piece, _ in files:
            piece.unlink()
        s.audio(tmp)
        if use:
            cache.mkdir(exist_ok=True)
            stage = cached.with_suffix(".tmp")
            shutil.copyfile(tmp, stage)
            stage.replace(cached)
            checksum.write_text(s.digest(cached), encoding="ascii")
    s.check(not flag.exists(), "cancelled")
    s.audio(tmp)
    tmp.rename(dest)
    return dict(
        id=row["id"],
        voice_id=key,
        cache_hit=hit,
        gpu_offload_verified=not hit,
        parts=len(parts),
        gpu_before=samples,
        speed=speed,
        **media(dest),
    )


def export(spec, items, folder, flag):
    """生成合并文件和可选字幕，时间轴不包含句后停顿。"""
    rows = spec["segments"]
    files = [
        (Path(item["path"]), row.get("pause_after_ms", 0))
        for item, row in zip(items, rows)
    ]
    wav = folder / ".mix.wav"
    bounds = join(files, wav)
    for item, (start, end, hz), row in zip(items, bounds, rows):
        item.update(start_ms=round(start * 1000 / hz), end_ms=round(end * 1000 / hz))
        if "target_ms" in row:
            item["overrun_ms"] = round(item["seconds"] * 1000) - row["target_ms"]
    result = media(wav)
    fmt = spec.get("output_format", "wav")
    dest = folder / (s.ident(spec.get("out", "merged")) + "." + fmt)
    if fmt == "mp3":
        mp3 = folder / ".mix.mp3"
        convert(wav, mp3, [], flag)
        wav.unlink()
        wav = mp3
        result.update(bytes=wav.stat().st_size, sha256=s.digest(wav))
    wav.rename(dest)
    result["path"] = str(dest)
    for kind in spec.get("subtitles", []):
        s.check(kind in ("srt", "vtt"), "invalid_subtitle")
        cues = ["WEBVTT\n"] if kind == "vtt" else []
        for i, (row, item) in enumerate(zip(rows, items), 1):
            text = " ".join(row["text"].split())
            cues.append(
                f"{i}\n{stamp(item['start_ms'], kind)} --> {stamp(item['end_ms'], kind)}\n{text}\n"
            )
        path = dest.with_suffix("." + kind)
        path.write_text("\n".join(cues), encoding="utf8")
        result[kind] = str(path)
    return result
