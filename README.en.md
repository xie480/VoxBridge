<h1 align="center">VoxBridge</h1>

<p align="center">
  <strong>Give local AI agents a voice.</strong><br>
  A reusable local speech synthesis skill powered by VoxCPM2
</p>

<p align="center"><a href="README.md">简体中文</a> · English · <a href="SKILL.md">Agent integration</a> · <a href="examples/scenes.json">Scene example</a></p>

---

Generate local speech from text or a cast of speakers. Each run produces a new directory with individual WAV files, a mix and a manifest. No background server or downloads are required.

## Why VoxBridge

Once a local voice model is deployed, each audio generation task still requires model paths, reference audio, transcripts, sampling options and an output directory. If every agent skill wraps the model independently, resources and voice configurations are duplicated and integration becomes harder to maintain.

VoxBridge is a reusable interface to an existing VoxCPM2 installation rather than a new TTS model. Stable segment IDs and verified caching allow videos, podcasts and multi-character dialogue to be revised without rerendering every unchanged line.

## Capabilities

| Feature | Description |
| --- | --- |
| Local diagnostics | Detect the executable, GGUF files, FFmpeg, GPU resources and writable output; no automatic model download |
| Authorized voice library | Register reference audio, transcripts, source, permission scope and hashes; update, disable and set defaults |
| Single and long text | Accept UTF-8 text or files, split by length and punctuation, and keep display and spoken text separate |
| Batch and multi-speaker narration | Assign stable IDs, characters and voices through a JSON manifest |
| Segment regeneration | Regenerate a chosen segment, reuse valid caches and preserve previous output versions |
| Audio and timeline | Individual WAVs, combined WAV/MP3, measured frames and duration, segment-level SRT/VTT |
| Resource management | Shared-home serial lock, bounded waiting, busy rejection, timeout, job status and cooperative cancellation |
| Agent interface | CLI and JSON stdin/stdout for local Codex, Dots with authorized local access and other local agents |

## Usage scenarios

| Scenario | How to use it |
| --- | --- |
| Spoken replies | Render a requested long response as audio without making every conversation voice-only |
| News podcast | Convert an authorized digest into a spoken script, synthesize by section and export MP3 |
| Interviews and study | Narrate questions, reviews and explanations without generating questions, scoring or performing speech recognition |
| Code-generated video | Produce speech per scene and use measured durations to schedule visuals; redo only changed lines |
| Audio comics | Select a reference voice per character and preserve dialogue IDs, pauses and subtitles |
| Blog posts and notes | Turn authorized text into offline listening files |

### Responsibilities and data flow

```mermaid
flowchart LR
  A[Local agent or authorized Dots] --> B[CLI / JSON]
  B --> C[Local configuration and voices]
  B --> D[Job state and serial lock]
  C --> E[Existing VoxCPM2 CUDA CLI]
  D --> E
  E --> F[WAV validation and optional FFmpeg]
  F --> G[Audio, subtitles and manifest]
  G --> A
```

No separate HTTP server, CUDA rebuild, model training or Docker is needed. The agent decides when to invoke the skill, which text and authorized voice to use, and when to retry. VoxBridge handles execution, validation and output artifacts.

## First recording

Use Windows, Python 3.13 and a trusted portable CUDA installation. The installation root must contain runtime/portable-cuda/voxcpm2-cli.exe and two files under models/ named VoxCPM2-BaseLM-Q8_0.gguf and VoxCPM2-Acoustic-F16.gguf. The executable needs --prompt-wav and --prompt-text support. Put FFmpeg on PATH for MP3, loudness processing or tempo changes.

Run from the repository root. Substitute your local directories for the placeholders below. Use one access-controlled directory outside the repository for all callers.

```powershell
$env:VOXBRIDGE_HOME = 'X:\private\voice'
New-Item -ItemType Directory -Force $env:VOXBRIDGE_HOME
@{ root = 'X:\VoxCPM2' } | ConvertTo-Json | Set-Content "$env:VOXBRIDGE_HOME\config.json" -Encoding utf8
python -m voxbridge doctor
```

Copy [the voice template](examples/voice.json) to your private directory as a.json. Supply an authorized mono 16-bit PCM WAV, an accurate UTF-8 transcript, the actual source and permission scope. Keep consent evidence private.

```powershell
python -m voxbridge voices register --config "$env:VOXBRIDGE_HOME\a.json"
python -m voxbridge voices default --id a
python -m voxbridge voices list
python -m voxbridge speak --text "Good morning." --out preview.wav
python -m voxbridge speak --text-file script.txt --voice a --out narration.mp3 --no-cache
```

Use voices show --id a for private details, voices disable --id a to disable and clear a matching default, or voices update --config with the complete record to refresh hashes and re-enable a voice.

### Voice configuration

No real-person or character recordings are bundled. A voice points to a local WAV and accurate UTF-8 transcript that the user has permission to use, together with its source, intended use and authorization scope. Registration verifies the audio and hashes. Update the record when the reference changes.

| Field | Purpose |
| --- | --- |
| voice_id / name / language | Stable ID, display name and language |
| reference / transcript | Authorized reference WAV and accurate transcript |
| source / authorization | Nonempty source and permission scope, to be verified by the user or host |
| scenarios / description | Intended scenarios and description |
| speed / style | Default tempo and model prompt, overridable by a job or segment |

The [voice template](examples/voice.json) contains no actual reference sound or consent. Registration does not establish public distribution rights.

## Scene production

Register an independent voice b for the example, or change the role mapping explicitly. Use a second terminal for status and cancellation during execution.

```powershell
python -m voxbridge batch --manifest examples/scenes.json --out-dir episode
python -m voxbridge status --job demo
python -m voxbridge batch --manifest examples/scenes.json --retry question
python -m voxbridge cancel --job demo
```

Without --manifest, batch reads schema_version 1 JSON from UTF-8 stdin. Check the exit code and JSON status before using merged.path. Only completed indicates a finished render. For partial, inspect current and segments, fix the problem and resubmit. Cancellation is cooperative. Each job ID points to its newest attempt. Prior manifests remain in output under the group name and a unique run directory.

Use unique lowercase ASCII IDs and file stems of up to 80 characters with digits, underscores or hyphens, starting with a letter or digit. Paths are rejected. Set spoken_text to override pronunciation while preserving text for captions. Yilena defaults to 伊蕾娜. Internal chunks use a 64-character limit. Voice selection follows explicit voice, role mapping, default_voice and local default. Segment speed and style take priority over job, voice and global values. Speed uses FFmpeg at 0.5–2 times normal tempo. Style is a model prompt. Optional normalize applies loudnorm per segment.

Set output_format to wav or mp3. Individual tracks stay WAV. Use subtitles with srt and vtt for segment boundaries measured from PCM frames before encoding. Captions exclude pause_after_ms (0–60000). Positive overrun_ms indicates speech longer than target_ms. No word alignment or automatic trimming is performed.

Retry forces the selected ID and reuses valid cache entries for other segments. With cache set to false, every segment runs again. Output files, state and requested subtitles remain private on disk. Text may be visible to local process inspection.

### Example batch manifest

This abbreviated two-segment example requires separately registered authorized voices a and b. See the [complete example](examples/scenes.json).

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

The manifest supplies the actual paths and measurements. A successful output directory can contain:

```text
output/<group>/<unique-version>/
├── opening.wav
├── question.wav
├── merged.wav
├── merged.srt
├── merged.vtt
└── manifest.json
```

### Video and agent handoff

- Segment manifests include the ID, actual voice, cache status, frames, sampling rate, duration, timeline coordinates, file hash and elapsed processing time.
- Edit display text and pronunciation separately. The caller decides scene durations; `overrun_ms` reports target-length differences instead of trimming speech.
- The timeline is frame-based and suitable for video scene scheduling; SRT/VTT timestamps describe segments, not word alignment.
- Using the same private home and valid cache, a segment can be rerendered without overwriting previous versions. Disabled, invalid or missing cache entries may require other segments to be regenerated.

## Resource handling and job states

| State | Meaning |
| --- | --- |
| running | A registered job is executing |
| completed | All segments and merge completed; verify files before delivery |
| partial | Some output exists but the job is incomplete; inspect and retry |
| failed | Analyze the structured error and retryability |
| cancel_requested | Cancellation was requested, not necessarily finished |
| cancelled | Execution stopped; do not present it as a finished audio product |

Exit code or file presence alone does not establish a complete job. Verify status, existence, format and duration. Sending the generated files requires an authorized file-access and attachment channel.

The lock covers one shared home. Set wait_seconds up to 3600 to wait for it. Waiting calls are not yet registered. Default minimum free GPU memory is 5600 MiB and the inference timeout is 180 seconds per chunk. A busy GPU or missing offload evidence prevents successful inference. Run isolated checks with python -m unittest discover -s tests -v.

## Privacy and cross-skill integration

| Integration | Responsibility and handoff |
| --- | --- |
| [DailyIntelligence](https://github.com/xie480/DailyIntelligence) | Owns news sources; the agent prepares an authorized spoken script for local synthesis |
| [AgoraMind](https://github.com/xie480/AgoraMind) | Owns topics, discussion and reviews; narrate selected text only with consent |
| [InterviewPilot](https://github.com/xie480/InterviewPilot) / [bagu-drill](https://github.com/xie480/bagu-drill) / [AlgoDrill](https://github.com/xie480/AlgoDrill) | Own training and scoring; VoxBridge only narrates text or character dialogue |
| [HueLoom](https://github.com/xie480/HueLoom) or a video project | Provide scene narration and an audio timeline, without generating visuals or editing the project |

These are possible uses of the unified CLI/JSON contract, not claims that production installations of all other skills already integrate with it.

- Only authorized text and voices enter the local synthesizer. No automatic networking, uploading, sharing or cloud fallback.
- Model weights, reference audio, transcripts, private configurations, generated files and logs stay outside the repository.
- Disabling cache does not erase previously generated audio, subtitles or job state; these files may contain confidential text or sounds.
- On GPU contention, missing models or unavailable local execution, explain the limitation. Never stop ComfyUI or other unrelated work automatically.

## Repository structure

```text
VoxBridge/
├── SKILL.md                # Agent entry point and local invocation rules
├── README.md
├── README.en.md
├── examples/
│   ├── voice.json          # Voice registration template
│   └── scenes.json         # Batch narration manifest
├── voxbridge/
│   ├── __main__.py          # CLI / JSON, job state and cancellation
│   ├── store.py             # Configuration, voices and path validation
│   └── synth.py             # CUDA calls, caching, audio and captions
└── tests/
    └── test_contract.py    # Isolated regression tests
```

The wrapper keeps code separate from large weights, reference media and personal data. First configure the runtime and authorized voices, run doctor and verify an actual WAV before processing long jobs.

## Local acceptance

Verified on Windows with an RTX 4060 Laptop GPU (8 GB), BaseLM Q8_0 + Acoustic F16 and the portable CUDA runtime:
- 9/9 automated regression tests passed; the real CLI detected both model files and FFmpeg.
- Three uncached segments with two separate synthetic reference voices took 41.000 seconds and produced an 18.977-second, 48 kHz WAV. GPU offload, file hashes and segment-level SRT/VTT timestamps were verified.
- One segment was regenerated in 7.398 seconds without changing the other segment hashes. An independent uncached single-text run took 13.563 seconds and produced 4.480 seconds of audio.
- MP3 export, busy-resource handling, error recovery and cancellation were tested locally.

These are case-specific measurements, not general performance guarantees. Synthetic references were used; subjective quality, voice similarity, word-by-word pronunciation, actual Dot attachment delivery and production cross-skill integration have not been fully accepted.

## License

Original source code and documentation for which Yilena holds the applicable rights are licensed under the [MIT License](LICENSE). Third-party assets, dependencies, models, trademarks, and external resources remain subject to their own terms. See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for the scope.
