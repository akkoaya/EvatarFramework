# EvatarFramework-plugins 集成

[EvatarFramework-plugins](https://github.com/akkoaya/EvatarFramework-plugins) 是独立的本地语音适配器包，提供 sherpa-onnx STT、MeloTTS TTS 和 Piper TTS 适配器。

## 安装

```bash
git clone https://github.com/akkoaya/EvatarFramework-plugins.git
python -m pip install -e EvatarFramework-plugins
```

## 模型文件

插件不包含模型权重。准备模型后，在 Provider 的 `settings` 中填写绝对路径。

ASR Zipformer 最少需要：

```text
tokens.txt
encoder.int8.onnx
decoder.int8.onnx
joiner.int8.onnx
```

MeloTTS VITS 通常需要：

```text
model.onnx
lexicon.txt
tokens.txt
date.fst
number.fst
phone.fst
```

## Provider 配置

| 能力 | `adapter` | `base_url` | 主要设置 |
| --- | --- | --- | --- |
| ASR | `sherpa-onnx-streaming` | `local://sherpa-onnx` | `tokens_path`、`encoder_path`、`decoder_path`、`joiner_path`、`model_type`、`sample_rate` |
| TTS | `sherpa-melo-tts` | `local://sherpa-melo-tts` | `model_path`、`lexicon_path`、`tokens_path`、可选 rule FST |
| TTS | `piper` | `local://piper` | `model_path`、可选 `config_path` |

## 运行特征

- 适配器在 Agent Worker 进程内加载 ONNX 文件。
- STT 接收 16 kHz PCM16，使用流式 Zipformer 解码并提供 interim 和 final 转写。框架从 `speech_started` 到首次非空 interim/final 计算 ASR 首字延迟；`RECOGNITION_USAGE.audio_duration` 只是输入音频时长。
- MeloTTS 按句子生成 PCM 音频段，由 `AgentSession` 负责播放顺序和取消。它声明 `TTSCapabilities(streaming=False)`，不是声学帧级流式；实时体验来自“流式 LLM 文本 -> 句子分段 -> 每句离线 VITS -> 立即播放”。
- TTS 首音频延迟（TTFB）是第一个句子文本块提交到首个音频帧的时间，受句子分段、`max_chunk_chars` 和单块 VITS 推理时间影响。完整回答的合成耗时另行记录，不能代替 TTFB。
- 不需要为适配器额外启动 HTTP、WebSocket 或模型服务端口。

模型下载、模型目录管理和硬件环境由部署方负责。完整参数表和离线诊断函数见插件仓库 README。
