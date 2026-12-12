# 部署 B 站学习助手

## 在 Linux / Codex 运行

需要 Python 3.12（带 venv 和 pip）和已登录的 Codex CLI。在仓库根目录运行 `./setup.sh`，新会话即可调用 `bili-study`。检查注册可运行 `codex mcp get bili-study`。需要登录态的功能可用插件扫码登录，无需填写 OpenAI API Key。其他系统见 [本机部署](FORK.md)。

## 接到私有 Sites 和项目 Chat

请求路径为项目 Chat → Sites 的 /mcp → 私有队列 → 主动轮询的 Linux 客户端 → B 站。Linux 客户端需要持续运行。Sites 和 Linux 是两个独立的授权位置。初次部署还需要 Node.js、Bash 及有发布权限的 Sites 项目。

1. 创建自己的私有 Sites 项目，选择仅自己可见，取得项目 ID、站点根地址及 Linux 访问私有站点所用的服务凭据。在 Sites 项目的服务端环境变量设置中一次填好下表。为新项目单独生成随机值并保存在自己的密码管理器中。
2. 在 Linux 克隆的仓库中运行 `./setup.sh sites`。向导一次收集该项目的地址、UID、服务凭据和两个共享密钥，验证 Worker 构建并生成 `sites/site.tar.gz`。Linux 配置保存在当前用户的 `~/.config/bili-study/<项目ID>.json`，文件权限为 0600。向导不需要小号 Cookie 或百炼 Key。
3. 通过 Sites 把生成的包部署到同一项目，选择私有发布。在项目 Chat 中启用该站点生成的插件。向导检测到可用的 systemd 用户管理器时会安装并启动每项目独立的服务，客户端退出后自动重启。已有配置可用 `.venv/bin/python sites/scripts/install-client-service.py ~/.config/bili-study/<项目ID>.json` 补装。需要注销后和机器开机时持续运行的账户，可由服务器管理员启用该用户的 linger。没有用户管理器时，向导打印启动命令，交由宿主进程管理器运行。整台容器被销毁时需要由宿主重新启动客户端并提供私有配置。先调用视频详情确认队列和 UID 校验通过。
4. 以后更新代码可运行 `.venv/bin/python sites/setup.py --rebuild 项目ID`，重新发布构建包并重启客户端。继续使用同一项目和同一份 Linux 配置；凭据到期或轮换时重新运行向导。

| Sites 服务端变量 | 内容 | Linux 端 |
| --- | --- | --- |
| LINUX_AGENT_TOKEN | 随机认证令牌，可用 `openssl rand -hex 32` 生成 | 向导填写同一值 |
| SECONDARY_CLIENT_KEY | AES-256 密钥，可用 `openssl rand -base64 32` 生成 | 向导填写同一值 |
| BILI_SECONDARY_SESSION | 已授权账号的会话 JSON，包含 sessdata、bili_jct、buvid3、dedeuserid（UID 用字符串）；完整值只填进 Sites 密钥输入框 | 每次任务在子进程内解密并核对账号 |
| DASHSCOPE_API_KEY | 启用已有云转写接口时填写阿里云百炼北京地域的 Key | 由 Worker 调用百炼 |

构建清单声明 R2 绑定 BUCKET 和 MCP 能力。在同一服务端项目设置中维护变量，构建包只含 Worker 和清单。每个使用者部署到自己的私有项目并授权自己的 B 站账号。旧百炼接口会向百炼提交音频并使用其额度；独立语音转写插件使用本地模型，单独维护。

平台字幕和语音识别分别报告来源。可在项目指令约定：优先获取平台字幕；确认该分 P 没有字幕且当前聊天可调用独立语音转写时，识别同一分 P。出现接口错误时保留实际错误。下载音轨被 CDN 拒绝时，即使成功读取详情或平台字幕，也无法由这次请求生成音频转写。

## Docker 自动恢复

对于没有 systemd 用户服务、但 Docker 随宿主启动的 Linux，可用以下命令接管已配置的客户端。先停掉同一项目的旧轮询进程，每个项目运行一份客户端。需要 Docker Compose v2、BuildKit 和系统 CA 文件 /etc/ssl/certs/ca-certificates.crt。

```bash
export BILI_CLIENT_CONFIG="$HOME/.config/bili-study/项目ID.json"
export BILI_CLIENT_USER="$(id -u):$(id -g)"
docker compose -p bili-study -f sites/compose.yaml up -d --build
docker compose -p bili-study -f sites/compose.yaml ps
```

BILI_CLIENT_USER 应与容器内看到的配置文件属主一致。采用默认 UID 映射的 rootless Docker 可能需要 0:0。配置以只读文件挂载。轮换配置后追加 --force-recreate 重新执行 up。Docker 保留容器和配置时，unless-stopped 策略会在进程退出或 Docker 重启后恢复客户端。手动停止、环境休眠或容器存储被清空时需要恢复宿主或再次运行上面的部署命令。
