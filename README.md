<h1 align="center">VoxBridge</h1>

<p align="center">
  <strong>声桥 · 让本地 AI Agent 开口说话</strong><br>
  基于 VoxCPM2 的通用本机语音合成 Skill
</p>

<p align="center">简体中文 · <a href="README.en.md">English</a> · <a href="SKILL.md">Agent 调用</a> · <a href="examples/scenes.json">分镜示例</a></p>

---

把一段文字或多角色台词交给本机 VoxCPM2，取回独立 WAV、合并音频和片段时间轴。修改一行台词时，沿用原 ID 和清单，其他片段可以直接复用。

## 第一次试听

在 Windows 仓库根目录运行 Python 3.13。先准备已有的 CUDA portable 运行包、NVIDIA 驱动和两个 GGUF。启用 MP3、响度或语速处理时还需 PATH 中的 FFmpeg。程序不会安装依赖或下载模型。

在仓库外选择仅本人可访问的本地目录，设置当前会话的 `VOXBRIDGE_HOME`。将下方占位路径换成真实目录。多个调用方应共享同一个私有目录，使显卡锁和音色库生效。

```powershell
$env:VOXBRIDGE_HOME = 'X:\private\voice'
New-Item -ItemType Directory -Force $env:VOXBRIDGE_HOME
@{ root = 'X:\VoxCPM2' } | ConvertTo-Json | Set-Content "$env:VOXBRIDGE_HOME\config.json" -Encoding utf8
python -m voxbridge doctor
```

在 root 下查找 `runtime/portable-cuda/voxcpm2-cli.exe` 和 `models/` 下的 `VoxCPM2-BaseLM-Q8_0.gguf`、`VoxCPM2-Acoustic-F16.gguf`。doctor 检查帮助参数、GGUF 文件头、首卡资源和输出可写性。实际推理才能确认模型能加载。

把 [音色模板](examples/voice.json) 复制到私有目录，填入已授权的单声道 16 位 PCM WAV、对应 UTF-8 准确转写、真实来源和使用范围。模板的授权字段留空，填写前不能注册。

```powershell
python -m voxbridge voices register --config "$env:VOXBRIDGE_HOME\a.json"
python -m voxbridge voices default --id a
python -m voxbridge voices list
python -m voxbridge speak --text "Yilena，早上好。" --out preview.wav
python -m voxbridge speak --text-file script.txt --voice a --out narration.mp3 --no-cache
```

用 `voices show --id a` 查看本机详情，输出含私有路径。用 `voices disable --id a` 停用并清除相应默认值。用 `voices update --config ...` 重新核对完整资料、更新摘要并启用。修改参考或转写后必须重新登记。试听直接使用 speak。

## 批量配音和局部修改

示例还需要独立注册音色 b。只有一种音色时，在自己的清单中明确更改角色映射。不要用重复音频冒充第二种声音。

```powershell
python -m voxbridge batch --manifest examples/scenes.json --out-dir episode
python -m voxbridge status --job demo
python -m voxbridge batch --manifest examples/scenes.json --retry question
python -m voxbridge cancel --job demo
```

在另一终端查询或取消运行中的任务。调用方也可以在仓库根目录以参数数组运行 `python -m voxbridge batch`，向 stdin 写入 UTF-8 JSON，读取 stdout 的单个 JSON 对象。检查退出码、success 和 status。只有 completed 表示音频交付成功。partial 时查看 segments 和 current，解决错误后重新提交原清单。failed、cancelled 都没有完整成品。cancel_requested 仅确认已提出请求。

- 输出保存在 `output/<out_dir 或 task_id>/<随机版本>/`，返回 folder 和 merged.path。每次产生独立 manifest.json，status 指向该 ID 最新执行。标识、目标文件主名和目录名限 1 至 80 位小写字母、数字、下划线和连字符，以字母或数字开头。禁止绝对路径和多层目录。
- 清单使用 schema_version 1。片段 id 唯一，text 用于字幕。spoken_text 可替换整个口播稿，否则独立的 Yilena 读作伊蕾娜。超过 64 字符按标点和长度切分，连续英文和数字尽量保留。重要姓名请用明确的短句。自动切分的内部句子共用原片段字幕。
- voice 优先于 roles 中的 role 映射，其次是 default_voice 和本机默认。speed 和 style 依次取片段、清单、音色、全局配置。speed 为 0.5 到 2 倍的 FFmpeg 后处理，默认 1。style 作为括号提示，效果取决于模型。seed 默认 42。normalize 默认关闭，开启后逐段使用 loudnorm。
- target 设置片段 WAV 主名。pause_after_ms 为 0 到 60000 毫秒。target_ms 产生 overrun_ms，正值表示超时，负值表示有余量。按需要调整台词或镜头，程序不会截断。out 指定合并主名，output_format 选 wav 或 mp3。subtitles 可列出 srt、vtt。起止时间按 PCM 帧四舍五入到毫秒，不含句后静音。MP3 使用编码前 PCM 时间轴，播放器可能引入编码延迟。没有词级对齐。
- --retry 强制指定 ID 重新推理，其余片段校验缓存后复用。缓存缺失或 cache 为 false 时也会重做其他片段。关闭缓存仍保留输出和状态。字幕含明文，命令行参数可能被本机进程查看，私有目录需限制访问。

## 资源和故障

每个私有目录同时运行一个合成任务。busy 时可设 wait_seconds 或 speak 的 --wait-seconds，最多等待 3600 秒，默认立即返回。等锁期间尚未登记任务。首卡空闲低于 min_free_mib（默认 5600）或利用率持续达到 80% 时返回 gpu_busy。单次推理 timeout 默认 180 秒。多个独立私有目录、其他软件和设备间不共享锁。异常断电可能留下 running 状态与未完成文件，检查进程后重新提交。

运行 `python -m unittest discover -s tests -v` 做隔离回归。参考 [VoxCPM](https://github.com/OpenBMB/VoxCPM) 和 [llama.cpp-omni](https://github.com/tc-mb/llama.cpp-omni/blob/master/tools/omni/voxcpm2/README.md)。本机版本使用 --prompt-wav 与 --prompt-text，其他版本请先核对 --help。

## 实际验收

在 Windows、RTX 4060 Laptop 8 GB、BaseLM Q8_0 + Acoustic F16 与 portable CUDA 环境中验证：
- 9/9 自动化回归通过，真实 CLI 能识别已安装模型及 FFmpeg。
- 两个独立合成测试音色、三段无缓存配音：耗时 41.000 秒，生成 48 kHz、18.977 秒 WAV；各段 GPU 卸载、文件摘要与 SRT/VTT 片段时间轴均核验。
- 单段重生成 7.398 秒，其他片段摘要保持不变；独立复验单次无缓存合成耗时 13.563 秒，音频 4.480 秒。
- MP3 导出、队列繁忙、失败恢复及取消经过本机测试。

这是特定机器上的一次验收，不代表其他设备性能。使用合成测试参考，未评价真实角色音色相似度；实际听感、逐字发音、Dots 正式附件交付及实际跨 Skill 集成尚未完整验收。
