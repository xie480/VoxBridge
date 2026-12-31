# VoxBridge

[中文](README.md) · [Agent instructions](SKILL.md) · [Scene manifest](examples/scenes.json)

Generate local speech from text or a cast of speakers. Each run produces a new directory with individual WAV files, a mix and a manifest. No background server or downloads are required.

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

The lock covers one shared home. Set wait_seconds up to 3600 to wait for it. Waiting calls are not yet registered. Default minimum free GPU memory is 5600 MiB and the inference timeout is 180 seconds per chunk. A busy GPU or missing offload evidence prevents successful inference. Run isolated checks with python -m unittest discover -s tests -v.
