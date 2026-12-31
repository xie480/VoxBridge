"""使用独立私有目录验证 CLI 边界，不使用个人音色。"""

import json
import os
import subprocess
import sys
import tempfile
import unittest
import wave
from pathlib import Path
from unittest.mock import patch
from voxbridge import synth
from voxbridge import store as s


class Contract(unittest.TestCase):
    """检查 JSON 协议、音频与进程隔离。"""

    def setUp(self):
        """创建每个用例独占的临时目录。"""
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.env = dict(os.environ, VOXBRIDGE_HOME=tmp.name)

    def cli(self, *args, data=None, ok=False):
        """执行真实模块入口并核对退出码与成功字段。"""
        result = subprocess.run(
            [sys.executable, "-m", "voxbridge", *args],
            env=self.env,
            input=json.dumps(data).encode(),
            capture_output=True,
            timeout=20,
        )
        body = json.loads(result.stdout)
        self.assertEqual(result.returncode, 0 if ok else 1, body)
        self.assertEqual(body["success"], ok)
        return body

    def test_missing(self):
        """缺失模型必须在执行任何程序前失败。"""
        exe = self.home / "runtime/portable-cuda/voxcpm2-cli.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        s.save(self.home / "config.json", dict(root=str(self.home)))
        self.assertEqual(self.cli("doctor")["error"], "missing_model")

    def test_paths(self):
        """拒绝保留设备名、重定向、跨目录和重复标识。"""
        for unsafe in ("../x", "CON", "D:escape", "x.y", "a/b", "a\\b", "file:stream"):
            self.assertEqual(self.cli("status", "--job", unsafe)["error"], "invalid_id")
        row = dict(id="x", text="你好")
        spec = dict(schema_version=1, segments=[row, row])
        self.assertEqual(self.cli("batch", data=spec)["error"], "invalid_segment")
        self.assertEqual(
            self.cli("speak", "--text", "test", "--out", "../outside.wav")["error"],
            "invalid_id",
        )

    def test_invalid_audio(self):
        """无效 WAV 不得注册为授权音色。"""
        bad = self.home / "bad.wav"
        bad.write_bytes(b"not a valid audio file")
        config = self.home / "v.json"
        s.save(
            config,
            dict(
                name="test",
                voice_id="test",
                language="zh",
                reference=str(bad),
                transcript=str(bad),
            ),
        )
        self.cli("voices", "register", "--config", str(config))
        self.assertEqual(self.cli("voices", "list", ok=True)["voices"], [])

    def test_split(self):
        """验证缩写数字和空文本边界。"""
        pieces = synth.split("甲" * 61 + "Python 3.13，U.S.A. 欢迎你。")
        self.assertIn("Python 3.13", pieces[1])
        self.assertTrue(all(len(p) <= synth.MAX_CHARS for p in pieces))
        with self.assertRaises(ValueError):
            synth.split("  ")

    def test_join(self):
        """合成 PCM 夹具，核对暂停与时间进位。"""
        src = self.home / "test.wav"
        with wave.open(str(src), "wb") as f:
            f.setparams((1, 2, 48000, 0, "NONE", ""))
            f.writeframes(b"\x01\x00" * 4800)
        dest = self.home / "mix.wav"
        bounds = synth.join([(src, 300), (src, 0)], dest)
        self.assertEqual(bounds[1], (19200, 24000, 48000))
        self.assertEqual(s.audio(dest), (24000, 48000))
        self.assertEqual(synth.stamp(3600123, "vtt"), "01:00:00.123")
        dest.write_bytes(dest.read_bytes()[:-2])
        with self.assertRaises(ValueError):
            s.audio(dest)

    def test_busy(self):
        """另一个进程持锁时不能启动后端。"""
        with patch.object(s, "HOME", self.home), s.lock("gpu"):
            self.assertEqual(self.cli("speak", "--text", "test")["error"], "busy")

    def test_timeout(self):
        """对隔离子进程验证超时回收。"""
        with self.assertRaisesRegex(ValueError, "timeout"):
            synth.run(
                [sys.executable, "-c", "import time; time.sleep(5)"],
                self.home / "cancel",
                0.1,
                self.home,
            )

    def test_input_contract(self):
        """拒绝歧义字段、未知角色和未授权参数。"""
        with self.assertRaisesRegex(ValueError, "duplicate_key"):
            s.parse('{"cache":false,"cache":true}')
        row = dict(id="x", text="测试", role="unknown")
        spec = dict(schema_version=1, segments=[row])
        self.assertEqual(self.cli("batch", data=spec)["error"], "unknown_role")
        spec["exe"] = "unsafe"
        self.assertEqual(self.cli("batch", data=spec)["error"], "unknown_option")
        self.assertEqual(self.cli("speak")["error"], "invalid_arguments")

    def test_cache(self):
        """用合成 PCM 替代推理，验证口播映射、损坏缓存和重做。"""
        ref = self.home / "sample.wav"
        with wave.open(str(ref), "wb") as f:
            f.setparams((1, 2, 48000, 0, "NONE", ""))
            f.writeframes(b"\x01\x00" * 4800)
        transcript = self.home / "sample.txt"
        transcript.write_text("你好", encoding="utf8")
        v = dict(
            reference=str(ref),
            transcript=str(transcript),
            source="fixture",
            authorization="test",
            enabled=True,
        )
        v.update(s.reference(v))
        env = ({}, "test", [], [], dict(default="a", voices={"a": v}))
        row = dict(id="one", text="欢迎Yilena来访")

        def fake(cmd, flag, timeout, cwd):
            """记录口播内容并模拟成功写入已知 WAV。"""
            self.assertEqual(cmd[2], "欢迎伊蕾娜来访")
            Path(cmd[cmd.index("-o") + 1]).write_bytes(ref.read_bytes())

        with (
            patch.object(s, "HOME", self.home),
            patch.object(s, "gpu", return_value=dict(free_mib=8000, utilization=0)),
            patch.object(synth, "run", side_effect=fake) as run,
        ):
            for i, hit in enumerate([False, True, False, False, False]):
                folder = self.home / str(i)
                folder.mkdir()
                if i == 2:
                    next((self.home / "cache").glob("*.wav")).write_bytes(b"broken")
                item = synth.segment(
                    row, dict(cache=i != 4), env, folder, folder / "cancel", i == 3
                )
                self.assertEqual(item["cache_hit"], hit)
            self.assertEqual(run.call_count, 4)
