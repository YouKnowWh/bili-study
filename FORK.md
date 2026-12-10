# 独立转写与评论

bili_transcribe 通过 B 站接口获取指定分 P 的音轨，再提交到 OpenAI Audio API，返回带时间戳的文本。执行端从 OPENAI_API_KEY 读取凭据，按 next_offset 获取后续页。手机端需要连接可访问 B 站和 OpenAI API 的云端执行环境。

bili_comments 支持 page（1–100）和 order（like 或 time），每次最多返回 20 条顶层评论。第 2 页起需要登录。参考 https://github.com/n1h04p/bili-study/issues/1 。

## 桌面执行端注册

使用 Python 3.12 创建 .venv，安装 requirements.txt。在该环境中运行 python register_global.py；Windows 也可以运行 Register-Global.cmd。凭据由执行端环境提供。B 站登录态由 Windows DPAPI 或 macOS 钥匙串管理。
