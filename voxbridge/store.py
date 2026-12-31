"""本机私有配置、授权音色和文件访问边界。"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import uuid
import wave
from datetime import datetime, timezone
from pathlib import Path
from contextlib import contextmanager
import msvcrt
import time

HOME = Path(os.environ.get("VOXBRIDGE_HOME", "")).resolve()
OUTPUT = HOME / "output"
CONFIG = HOME / "config.json"
LIB = HOME / "voices.json"


def check(ok, code):
    """条件不成立时抛出可公开的错误码。"""
    if not ok:
        raise ValueError(code)


def ident(value):
    """返回可安全作为 Windows 文件名的短标识。"""
    check(
        isinstance(value, str)
        and re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,79}", value)
        and not os.path.isreserved(value),
        "invalid_id",
    )
    return value


def local(path):
    """拒绝显式网络共享与解析后指向共享的本地路径。"""
    check(not str(path).replace("/", chr(92)).startswith(chr(92) * 2), "remote_path")
    resolved = Path(path).resolve()
    check(not str(resolved).startswith(chr(92) * 2), "remote_path")
    return resolved


def read(path):
    """读取 UTF-8 JSON 文件并返回对象。"""
    file = local(path)
    return file.read_text(encoding="utf-8-sig")


def load(path):
    """返回解析后的本地数据。"""
    return parse(read(path))


def unique(pairs):
    """同名键可能覆盖授权或缓存选择，拒绝歧义。"""
    data = dict(pairs)
    check(len(data) == len(pairs), "duplicate_key")
    return data


def parse(text):
    """解析严格对象键的 JSON 文档。"""
    return json.loads(text, object_pairs_hook=unique)


def save(path, data):
    """在同目录原子替换本工具维护的数据。"""
    tmp = path.with_suffix("." + uuid.uuid4().hex)
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf8")
    tmp.replace(path)


def digest(path):
    """分块计算文件摘要，避免把权重载入内存。"""
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


@contextmanager
def lock(name, wait=0):
    """持有指定本地资源的字节锁，进程退出即释放。"""
    with (HOME / (name + ".lock")).open("a+b") as stream:
        stream.seek(0)
        deadline = time.monotonic() + wait
        while True:
            try:
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                break
            except PermissionError:
                check(time.monotonic() < deadline, "busy")
                time.sleep(0.2)
        yield


def audio(path):
    """将 WAV 解码错误归为输入音频错误。"""
    try:
        return pcm(path)
    except (EOFError, wave.Error) as exc:
        raise ValueError("invalid_audio") from exc


def pcm(path):
    """核对单声道 PCM 数据量、非静音和采样率，返回帧数与频率。"""
    with wave.open(str(path)) as wav:
        n, hz = wav.getnframes(), wav.getframerate()
        raw = wav.readframes(n)
        check(
            wav.getnchannels() == 1
            and wav.getsampwidth() == 2
            and hz > 0
            and len(raw) == 2 * n
            and any(raw),
            "invalid_audio",
        )
        return n, hz


def settings():
    """验证受信安装目录并返回程序与两份权重。"""
    cfg = load(CONFIG)
    check(Path(cfg["root"]).is_absolute(), "invalid_root")
    root = local(cfg["root"])
    exe = root / "runtime/portable-cuda/voxcpm2-cli.exe"
    check(exe.is_file(), "missing_runtime")
    models = [
        root / "models" / f"VoxCPM2-{part}.gguf"
        for part in ("BaseLM-Q8_0", "Acoustic-F16")
    ]
    for path in models:
        check(path.is_file(), "missing_model")
        with path.open("rb") as f:
            check(f.read(4) == b"GGUF", "invalid_model")
    return cfg, exe, models


def gpu():
    """读取首卡剩余显存与利用率，无法探测时拒绝推理。"""
    tool = shutil.which("nvidia-smi.exe")
    check(tool, "gpu_unknown")
    result = subprocess.check_output(
        [
            tool,
            "-i",
            "0",
            "--query-gpu=memory.free,utilization.gpu",
            "--format=csv,noheader,nounits",
        ],
        timeout=10,
        stderr=subprocess.DEVNULL,
    )
    free, use = map(int, result.split(b","))
    return dict(free_mib=free, utilization=use)


def doctor():
    """探测版本能力、模型和输出写权限，返回诊断摘要。"""
    cfg, exe, models = settings()
    help_text = subprocess.run([exe, "--help"], capture_output=True, timeout=20)
    check(
        all(
            arg in help_text.stdout + help_text.stderr
            for arg in (b"--prompt-wav", b"--prompt-text", b"--seed", b"--steps")
        ),
        "unsupported_runtime",
    )
    probe = OUTPUT / uuid.uuid4().hex
    probe.touch(exist_ok=False)
    probe.unlink()
    return dict(
        runtime=exe.name,
        models=[p.name for p in models],
        output=str(OUTPUT),
        gpu=gpu(),
        ffmpeg=bool(shutil.which("ffmpeg")),
    )


def library():
    """加载音色目录，首次注册前为空。"""
    return load(LIB) if LIB.exists() else {"voices": {}}


def reference(v):
    """验证本机参考素材并返回绑定的音频和转写摘要。"""
    wav = local(v["reference"])
    audio(wav)
    text = read(v["transcript"]).strip()
    check(
        text and v["authorization"].strip() and v["source"].strip(),
        "missing_consent_or_text",
    )
    return dict(
        sha256=digest(wav), text_sha256=hashlib.sha256(text.encode()).hexdigest()
    )


def voices(args):
    """按子命令读取或原子更新音色库，注册和修改需完整配置。"""
    with lock("voices"):
        db = library()
        items = db["voices"]
        op = args.action
        if op == "list":
            return dict(
                default=db.get("default"),
                voices=[
                    {k: v[k] for k in ("voice_id", "name", "enabled")}
                    for v in items.values()
                ],
            )
        if op in ("register", "update"):
            v = load(args.config)
            key = ident(v["voice_id"])
            check(
                key != "default" and ((key in items) == (op == "update")),
                "voice_conflict",
            )
            for field in ("reference", "transcript"):
                v[field] = str(local(v[field]))
            check(v["name"].strip() and v["language"].strip(), "invalid_voice")
            now = datetime.now(timezone.utc).isoformat()
            v.update(
                reference(v),
                enabled=True,
                created=items.get(key, {}).get("created", now),
                modified=now,
            )
            items[key] = v
        else:
            key = ident(args.id)
            check(key in items, "unknown_voice")
            if op == "show":
                return items[key]
            if op == "disable":
                items[key]["enabled"] = False
                items[key]["modified"] = datetime.now(timezone.utc).isoformat()
                if db.get("default") == key:
                    db.pop("default")
            elif op == "default":
                check(items[key]["enabled"], "disabled_voice")
                db["default"] = key
        save(LIB, db)
        return dict(voice_id=key)
