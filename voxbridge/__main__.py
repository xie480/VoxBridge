"""VoxBridge 的 JSON 命令行入口和任务状态管理。"""

import argparse
import os
import json
import sys
import time
import uuid
from pathlib import Path
from . import store as s
from . import synth


def error(exc):
    """只返回错误分类，避免泄漏正文、参考路径和子进程命令。"""
    code = (
        str(exc)
        if type(exc) is ValueError and str(exc).isidentifier()
        else type(exc).__name__
    )
    return dict(
        error=code, retryable=code in ("busy", "gpu_busy", "timeout", "backend_failed")
    )


def jobfile(key):
    """返回受限任务标识对应的状态文件。"""
    return s.HOME / (s.ident(key) + ".job.json")


def execute(spec, retry=None):
    """保存任务进度，每次执行写入独立版本，保留已完成片段。"""
    key = s.ident(spec.get("task_id", uuid.uuid4().hex))
    path = jobfile(key)
    s.check(
        set(spec)
        <= set(
            "schema_version task_id segments default_voice roles speed style output_format normalize subtitles out out_dir cache wait_seconds".split()
        ),
        "unknown_option",
    )
    rows = spec["segments"]
    s.check(
        spec["schema_version"] == 1
        and rows
        and spec.get("output_format", "wav") in ("wav", "mp3"),
        "invalid_manifest",
    )
    ids = set()
    targets = set()
    out = s.ident(spec.get("out", "merged"))
    s.check(
        all(kind in ("srt", "vtt") for kind in spec.get("subtitles", [])),
        "invalid_subtitle",
    )
    s.check(
        type(spec.get("cache", True)) is bool
        and type(spec.get("normalize", False)) is bool,
        "invalid_option",
    )
    for row in rows:
        s.check(
            set(row)
            <= set(
                "id text spoken_text voice role pause_after_ms target target_ms style speed seed".split()
            ),
            "unknown_segment_option",
        )
        name = s.ident(row["id"])
        pause = row.get("pause_after_ms", 0)
        s.check(
            name not in ids
            and row["text"].strip()
            and type(pause) is int
            and 0 <= pause <= synth.MAX_PAUSE,
            "invalid_segment",
        )
        target = s.ident(row.get("target", name))
        s.check(
            target not in targets and target not in (out, "merged"), "duplicate_target"
        )
        targets.add(target)
        s.check(
            "role" not in row or "voice" in row or row["role"] in spec.get("roles", {}),
            "unknown_role",
        )
        ids.add(name)
    s.check(retry is None or retry in ids, "unknown_segment")
    wait = spec.get("wait_seconds", 0)
    s.check(type(wait) is int and 0 <= wait <= 3600, "invalid_wait")
    with s.lock("gpu", wait):
        started = time.monotonic()
        folder = s.OUTPUT / s.ident(spec.get("out_dir", key)) / uuid.uuid4().hex
        s.check(folder.resolve().is_relative_to(s.OUTPUT.resolve()), "outside_output")
        folder.mkdir(parents=True)
        flag = folder / ".cancel"
        state = dict(
            task_id=key,
            status="running",
            folder=str(folder),
            segments=[],
            total=len(rows),
        )
        s.save(path, state)
        try:
            cfg, exe, models = s.settings()
            state["models"] = [p.name for p in models]
            versions = [s.digest(p) for p in [exe, *models]]
            env = (cfg, exe, models, versions, s.library())
            for row in rows:
                s.check(not flag.exists(), "cancelled")
                state["current"] = row["id"]
                s.save(path, state)
                before = time.monotonic()
                item = synth.segment(row, spec, env, folder, flag, retry == row["id"])
                item["elapsed"] = round(time.monotonic() - before, 3)
                state["segments"].append(item)
                s.save(path, state)
            s.check(not flag.exists(), "cancelled")
            state["merged"] = synth.export(spec, state["segments"], folder, flag)
            state["status"] = "completed"
        except Exception as exc:
            state.update(error(exc))
            state["status"] = (
                "cancelled"
                if state["error"] == "cancelled"
                else ("partial" if state["segments"] else "failed")
            )
        state["elapsed"] = round(time.monotonic() - started, 3)
        s.save(folder / "manifest.json", state)
        s.save(path, state)
        return state


class Parser(argparse.ArgumentParser):
    """将命令格式错误转换为不含原始参数的 JSON 错误。"""

    def error(self, message):
        """忽略可能包含私有文本的参数提示，通知调用方检查语法。"""
        raise ValueError("invalid_arguments")


def main():
    """解析显式命令或标准输入，返回结构化执行结果。"""
    parser = Parser(prog="voxbridge")
    sub = parser.add_subparsers(dest="op", required=True)
    sub.add_parser("doctor")
    v = sub.add_parser("voices")
    v.add_argument(
        "action", choices=["register", "update", "list", "show", "disable", "default"]
    )
    v.add_argument("--id")
    v.add_argument("--config")
    for name in ("status", "cancel"):
        sub.add_parser(name).add_argument("--job", required=True)
    b = sub.add_parser("batch")
    b.add_argument("--manifest", default="-")
    b.add_argument("--retry")
    b.add_argument("--out-dir")
    p = sub.add_parser("speak")
    group = p.add_mutually_exclusive_group(required=True)
    group.add_argument("--text")
    group.add_argument("--text-file")
    p.add_argument("--voice", default="default")
    p.add_argument("--out", default="speech.wav")
    p.add_argument("--job")
    p.add_argument("--wait-seconds", type=int, default=0)
    p.add_argument("--no-cache", action="store_true")
    args = parser.parse_args()
    home = os.environ.get("VOXBRIDGE_HOME", "")
    s.check(
        Path(home).is_absolute() and not str(s.HOME).startswith(chr(92) * 2),
        "invalid_home",
    )
    s.check(
        not s.HOME.is_relative_to(Path(__file__).resolve().parents[1]),
        "private_home_in_repo",
    )
    s.check(s.OUTPUT.resolve().is_relative_to(s.HOME), "outside_output")
    s.OUTPUT.mkdir(parents=True, exist_ok=True)
    if args.op == "doctor":
        return s.doctor()
    if args.op == "voices":
        return s.voices(args)
    if args.op in ("status", "cancel"):
        state = s.load(jobfile(args.job))
        if args.op == "cancel":
            s.check(state["status"] == "running", "not_running")
            (Path(state["folder"]) / ".cancel").touch()
            return dict(status="cancel_requested", task_id=args.job)
        return state
    if args.op == "batch":
        spec = (
            s.parse(sys.stdin.buffer.read().decode("utf-8-sig"))
            if args.manifest == "-"
            else s.load(args.manifest)
        )
        if args.out_dir:
            spec["out_dir"] = args.out_dir
        return execute(spec, args.retry)
    text = args.text if args.text is not None else s.read(args.text_file)
    stem, fmt = args.out.rsplit(".", 1)
    return execute(
        dict(
            task_id=args.job or uuid.uuid4().hex,
            schema_version=1,
            segments=[dict(id="line", text=text, voice=args.voice)],
            out=stem,
            output_format=fmt,
            cache=not args.no_cache,
            wait_seconds=args.wait_seconds,
        )
    )


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf8")
    try:
        result = main()
        result["success"] = result.get("status") not in (
            "failed",
            "partial",
            "cancelled",
        )
    except Exception as exc:
        result = dict(success=False, status="failed", **error(exc))
    print(json.dumps(result, ensure_ascii=False))
    sys.exit(0 if result["success"] else 1)
