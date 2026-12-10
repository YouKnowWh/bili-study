# 本地转写与跨项目使用

本 fork 增加 `bili_transcribe(bvid, page=1, language="zh", offset=0, limit=100)`。它通过 B 站播放接口获取该分P的 DASH 音轨，在本机解码，用 whisper.cpp 的 whisper-cli 和多语言 GGML 模型转写并缓存时间戳。单分P最多四小时、压缩音轨最多 256 MiB。用 next_offset 读取后续识别结果。首次调用耗时取决于设备和音轨，客户端需允许长时间调用。无需 OpenAI API key。

`bili_comments` 支持 page（1–100）和 order（like 或 time）；第 2 页起需要本设备登录。每次最多返回顶层评论 20 条。来源见 [上游 issue #1](https://github.com/n1h04p/bili-study/issues/1)。

## Windows

使用 Python 3.12 建立仓库内 .venv，安装 requirements-lock.txt。设置 BILI_WHISPER_CLI 为 whisper-cli.exe 的路径，BILI_WHISPER_MODEL 为模型路径，然后双击 Register-Global.cmd。工作区有相邻的 transcription-tools 目录时，启动器自动寻找该目录中的 whisper-cpp 和 ggml-small-q5_1.bin。注册写入当前用户的 Codex MCP 配置，保留仓库及虚拟环境的位置。

## macOS

需要已登录的 Codex CLI、Python 3.12、whisper-cli 和已下载的 whisper.cpp 多语言模型。在仓库根目录运行：

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python register_global.py --model /实际路径/ggml-small.bin
codex mcp get bili-study
```

每台设备分别注册一次。新的 Codex 会话会读取该设备的用户配置。B 站登录需在使用账号功能的设备上单独扫码。Windows 使用 DPAPI，macOS 使用当前用户的钥匙串。命令行测试使用 plugin/server.py 的 --call transcribe，参数与 MCP 相同，运行时须提供 BILI_WHISPER_MODEL 和 BILI_WHISPER_CLI（或让 whisper-cli 在 PATH 中可用）。


## Linux

在仓库根目录用 Python 3.12 创建虚拟环境、安装依赖并注册本机 MCP 服务：

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
codex mcp add bili-study -- "$PWD/.venv/bin/python" "$PWD/plugin/server.py"
```

Linux 使用当前用户的私有密钥文件加密保存登录状态。重用已有会话需要相同的凭证数据和密钥。注册适用于该用户的本机 Codex 环境。

顶层评论返回字符串 ID 和回复数。向 `bili_comments` 传入顶层评论的 `root_id` 与 `page` 可继续读取该楼的回复；楼内顺序由平台决定。
