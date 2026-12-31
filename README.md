<h1 align="center">VoxBridge</h1>

<p align="center">
  <strong>声桥 · 让本地 AI Agent 开口说话</strong><br>
  基于 VoxCPM2 的通用本机语音合成 Skill
</p>

<p align="center">简体中文 · <a href="README.en.md">English</a> · <a href="SKILL.md">Agent 调用</a> · <a href="examples/scenes.json">分镜示例</a></p>

---

把一段文字或多角色台词交给本机 VoxCPM2，取回独立 WAV、合并音频和片段时间轴。修改一行台词时，沿用原 ID 和清单，其他片段可以直接复用。

## 为什么需要 VoxBridge

本地语音模型部署成功以后，每次通过命令行生成音频仍然要重复填写模型路径、参考语音、转写、语速、种子和输出目录。多个 Agent Skills 分别对接模型，又容易出现重复部署、音色配置不一致、资源冲突以及难以复用的音频文件。

VoxBridge 不再构建新的 TTS 模型，而是把已部署的 VoxCPM2 封装成其他 Agent 可调用的本机语音能力。对于需要长期保持音色的视频、播客和角色对白，稳定的片段 ID 与可校验缓存也能降低反复生成整段音频的成本。

## 核心能力

| 功能 | 说明 |
| --- | --- |
| 本机环境检查 | 发现实际可执行程序、GGUF 权重、FFmpeg、显卡及输出路径，不自动下载模型 |
| 授权音色库 | 记录参考音频、对应转写、来源、使用权限与摘要；支持注册、更新、停用和默认音色 |
| 单次与长稿合成 | UTF-8 文本或文本文件输入；语义/长度分段，保留字幕原文与独立口播文本 |
| 批量与多角色 | 用 JSON 清单定义稳定片段 ID、角色与音色映射，在同一任务内按顺序合成 |
| 局部重生成 | 修改指定片段并重新合成，其余有效缓存可复用；每次输出独立版本目录 |
| 音频与时间轴 | 输出独立 WAV、合并 WAV/MP3、实际帧数与时长、片段级 SRT/VTT |
| GPU 资源管理 | 私有目录内串行锁、有限等待、忙时拒绝、超时、任务状态及协作式取消 |
| Agent 接口 | CLI 与 JSON stdin/stdout，可用于本机 Codex、获准访问本机的 Dots 及其他本地 Agent |

## 适用场景

| 场景 | 如何使用 |
| --- | --- |
| 日常语音回复 | 将用户指定的长回答生成可收听音频，不强制每天播报 |
| 新闻播客 | 将日报改写为口语稿，再按段落合成、拼接并导出 MP3 |
| 面试与学习 | 为题目、复盘和知识讲解配音；不负责出题、评分、语音识别或实时交互 |
| 代码视频 | 按镜头规划声音，使用真实片段时长安排视频时间轴，并仅重做修改过的台词 |
| 有声漫画 | 按角色及分镜分别指定参考音色，保留对白 ID、停顿和字幕 |
| 博客与学习资料 | 将已获授权的文章、技术笔记或复习概要转为离线收听文件 |

### 职责与数据流

```mermaid
flowchart LR
  A[本机 Agent / 获授权的 Dots] --> B[CLI / JSON]
  B --> C[本机配置与音色库]
  B --> D[任务状态与串行锁]
  C --> E[现有 VoxCPM2 CUDA CLI]
  D --> E
  E --> F[WAV 校验与可选 FFmpeg]
  F --> G[音频、字幕、任务清单]
  G --> A
```

无需独立 HTTP 服务、CUDA 重新编译、额外模型训练或 Docker。Agent 决定何时调用、使用哪段文本、选择及授权音色和是否需要重试；VoxBridge 执行合成、文件校验和结果交付。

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

### 音色配置的意义

项目不内置任何真人或角色音频。音色配置指向用户有权使用的本机 WAV 及其准确转写，并记录来源、用途和授权说明。注册时校验 WAV、转写和摘要；引用发生变化时需要重新登记，不能使用旧摘要冒充同一音色。

| 字段 | 用途 |
| --- | --- |
| voice_id / name / language | 稳定标识、展示名及语言 |
| reference / transcript | 已授权的参考 WAV 与准确 UTF-8 转写 |
| source / authorization | 非空的真实来源及使用授权范围；需由用户或宿主核验 |
| scenarios / description | 记录用途与音色描述 |
| speed / style | 音色默认语速和模型提示，可由任务或片段覆盖 |

项目的 [音色配置模板](examples/voice.json) 不包含实际参考文件或用户授权。登记成功也不代表拥有对外发布的声音权利。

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

### JSON 清单示例

以下是两段台词示意，需要预先注册具有对应权限的音色 a、b。可以用自己的本机清单替换，或直接参考 [完整三段示例](examples/scenes.json)。

```json
{
  "schema_version": 1,
  "task_id": "video-intro",
  "default_voice": "a",
  "roles": { "host": "b" },
  "output_format": "wav",
  "subtitles": ["srt", "vtt"],
  "segments": [
    {
      "id": "opening",
      "text": "Yilena 的作品介绍",
      "spoken_text": "伊蕾娜的作品介绍",
      "pause_after_ms": 300
    },
    {
      "id": "question",
      "role": "host",
      "text": "今天要介绍什么功能？",
      "target_ms": 3000
    }
  ]
}
```

输出示例中的文件位置由真实任务决定；调用方应以返回的绝对路径、帧数、摘要及状态为准：

```text
output/<分组>/<随机版本>/
├── opening.wav
├── question.wav
├── merged.wav
├── merged.srt
├── merged.vtt
└── manifest.json
```

### 交付给视频或其他 Agent

- 每段清单记录 `id`、`voice_id`、是否命中缓存、实际帧数、采样率、秒数、起止时间、文件摘要与合成耗时；合并项另有实际音频和字幕文件路径。
- 修改画面文字与口播发音可以分开处理；固定镜头长度由调用方决定，`overrun_ms` 仅提示目标时长与合成语音差异，不自动切掉台词。
- 音频时间轴以 PCM 帧为依据，第三方视频工程可以据此安排镜头。SRT/VTT 采用片段级时间戳，不声称提供逐词时间戳。
- 使用相同私有目录及成功缓存，局部重生成时不覆盖旧版本。如果缓存关闭、损坏或参数发生变化，可能需要重新合成其他片段。

### 任务状态

| 状态 | 含义 |
| --- | --- |
| running | 正在执行已登记任务；可另开终端查看进度 |
| completed | 任务完整结束；检查实际文件存在后才交付 |
| partial | 有片段成功但整体未完成；保留已有文件，定位错误后重试 |
| failed | 任务失败，检查结构化错误与是否可重试 |
| cancel_requested | 已提出取消请求，不代表后端进程已经结束 |
| cancelled | 任务执行已取消，不应交付为完整成品 |

不要将退出码 0 或文件名的存在单独视为完整成功。必须核对返回的状态、存在性、实际格式和时长；对外返回音频需要授权的文件访问和附件通道。

## 资源和故障

每个私有目录同时运行一个合成任务。busy 时可设 wait_seconds 或 speak 的 --wait-seconds，最多等待 3600 秒，默认立即返回。等锁期间尚未登记任务。首卡空闲低于 min_free_mib（默认 5600）或利用率持续达到 80% 时返回 gpu_busy。单次推理 timeout 默认 180 秒。多个独立私有目录、其他软件和设备间不共享锁。异常断电可能留下 running 状态与未完成文件，检查进程后重新提交。

运行 `python -m unittest discover -s tests -v` 做隔离回归。参考 [VoxCPM](https://github.com/OpenBMB/VoxCPM) 和 [llama.cpp-omni](https://github.com/tc-mb/llama.cpp-omni/blob/master/tools/omni/voxcpm2/README.md)。本机版本使用 --prompt-wav 与 --prompt-text，其他版本请先核对 --help。

## 本地隐私与跨 Skill 联动

| 联动对象 | 职责与交付 |
| --- | --- |
| [DailyIntelligence](https://github.com/xie480/DailyIntelligence) | 由它负责资讯与来源，Agent 把已授权内容变成口语稿，VoxBridge 负责实际音频 |
| [AgoraMind](https://github.com/xie480/AgoraMind) | 议题、讨论和复盘由它负责；经用户授权才朗读指定文本 |
| [InterviewPilot](https://github.com/xie480/InterviewPilot) / [bagu-drill](https://github.com/xie480/bagu-drill) / [AlgoDrill](https://github.com/xie480/AlgoDrill) | 原技能仍负责面试、训练和判分；VoxBridge 只输出朗读或角色配音 |
| [HueLoom](https://github.com/xie480/HueLoom) 或代码视频工程 | 从分镜、旁白文本到音频清单；不替其他项目生成画面或剪辑 |

上述为可通过统一 CLI/JSON 接入的使用方向，不表示其他 Skill 的生产环境都已安装或完成联动。

- 只将授权的正文和音色传给本机合成程序；不会自动联网、上传、分享或使用云服务回退。
- 模型权重、音色、转写、私人配置、实际生成文件与日志均不纳入仓库。
- 关闭缓存不会删除已经生成的音频、字幕或状态；这些文件可能包含原文或私人声音，应置于受保护的本机目录。
- 显卡繁忙、模型缺失或 Dots 无法连接本机时，应如实返回限制而不是改用第三方在线音色。不会自动杀死 ComfyUI 等其他软件。

## 项目结构

```text
VoxBridge/
├── SKILL.md                # Agent 入口与本机调用规则
├── README.md
├── README.en.md
├── examples/
│   ├── voice.json          # 音色登记模板
│   └── scenes.json         # 批量语音清单
├── voxbridge/
│   ├── __main__.py          # CLI / JSON、任务状态与取消
│   ├── store.py             # 配置、音色和路径校验
│   └── synth.py             # CUDA 合成、缓存、音频和字幕
└── tests/
    └── test_contract.py    # 隔离回归测试
```

代码封装与大型权重、参考素材及用户数据分离。首次使用先配置本地运行环境和授权音色，运行 doctor，成功生成实际 WAV 后再执行长任务。

## 实际验收

在 Windows、RTX 4060 Laptop 8 GB、BaseLM Q8_0 + Acoustic F16 与 portable CUDA 环境中验证：
- 9/9 自动化回归通过，真实 CLI 能识别已安装模型及 FFmpeg。
- 两个独立合成测试音色、三段无缓存配音：耗时 41.000 秒，生成 48 kHz、18.977 秒 WAV；各段 GPU 卸载、文件摘要与 SRT/VTT 片段时间轴均核验。
- 单段重生成 7.398 秒，其他片段摘要保持不变；独立复验单次无缓存合成耗时 13.563 秒，音频 4.480 秒。
- MP3 导出、队列繁忙、失败恢复及取消经过本机测试。

这是特定机器上的一次验收，不代表其他设备性能。使用合成测试参考，未评价真实角色音色相似度；实际听感、逐字发音、Dots 正式附件交付及实际跨 Skill 集成尚未完整验收。

## 开源许可

本仓库中 Yilena 拥有相应权利的原创代码及文档采用 [MIT License](LICENSE)。第三方素材、依赖、模型、商标及外部资料继续受其各自条款约束，详细范围见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
