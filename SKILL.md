---
name: voxbridge
description: 用户明确要求本机朗读、语音合成、按角色配音、片段重做或导出语音字幕时，调用已配置的 Windows VoxCPM2。适用于本地 Agent 和获准访问本机的 Dots。
---

从本文件所在目录运行 Python 3.13，复用受信任的 VOXBRIDGE_HOME。先执行 `python -m voxbridge doctor` 和 `python -m voxbridge voices list`。本机不可达、运行环境缺失或音色不可用时，说明具体限制并保留文字。禁止替换为云服务。

只读取明确授权的正文。口播稿剔除凭据、无关路径、网址与代码，原稿保留来源。音色登记需要明确的授权和准确转写。不要自动注册、分享、播放、上传、发布或修改其他 Skill。

简短试听使用 `python -m voxbridge speak --text-file script.txt --voice default --out preview.wav`。长稿、角色台词与敏感内容优先用参数数组启动 `python -m voxbridge batch`，将 [示例](examples/scenes.json) 同结构的 JSON 经 UTF-8 stdin 传入。给出唯一 task_id，保留稳定的片段 id。需要隐私时显式设 cache 为 false，说明输出文件仍保留。先试听代表句再制作整批。

检查退出码、success 和 status。仅 completed 且文件存在时交付 merged.path，需要时附上 manifest.json 和字幕。Dots 必须有授权的本机执行与附件通道才能发送附件。无法访问时说明限制，不构造链接。partial 先报告失败片段，修正后按原清单重试。busy 时等待或提示用户，禁止停止其他任务。仅按用户要求取消对应 job。

参数、语速、字幕边界与重试限制见 [使用说明](README.md)。
