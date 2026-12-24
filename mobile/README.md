# X 视频下载器 · 手机端

**GodLin** · 本分支提供自托管网页和待验证的 HarmonyOS 工程。欢迎认领[手机端开发计划](../MOBILE.md)里的任务，也可以直接提交测试反馈。手机端 Pull Request 的目标分支为 `codex/mobile`，详见[贡献指南](../CONTRIBUTING.md)。

## 在电脑上试用手机网页

建议使用 Python 3.12。在仓库根目录执行以下命令。

```sh
cd mobile/web
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python local.py
```

按提示设置访问密码，在同一台电脑的浏览器打开 [普通页面](http://127.0.0.1:18796/xvideo/) 或 [鸿蒙布局](http://127.0.0.1:18796/xvideo/harmony/)。可用浏览器的移动设备模式预览。按 Ctrl+C 退出。再次启动会清除本地登录会话，历史保存在 `web/data/state.sqlite3`。

- 每行粘贴一条公开推文链接。带有 `/video/2` 的链接可选只保存第二个视频。
- 手机浏览器优先直连视频源。网络请求失败时，服务端可以中转。多个视频可以在设备上打包成 ZIP，大文件需要足够内存。
- 文件由浏览器保存。服务端记录任务状态、文件名和设备等信息，同一实例的登录者共享历史。浏览器接手下载后请在设备上核对实际文件。
- 解析会向 FxTwitter 提交公开推文编号，视频来自 video.twimg.com。请只保存自己有权下载的内容。

## 在手机上连接自己的服务

`local.py` 只监听本机回环地址。要在手机上使用，请单独部署 HTTPS 服务。生产环境从 `mobile/web` 启动 `server:app`，使用以下环境变量，仓库不含预设密码、签名密钥或线上地址。

| 变量 | 配置方式 |
| --- | --- |
| `XV_ORIGIN` | 外部访问来源，例如 `https://download.example.org`。包含协议和非默认端口，不带路径和末尾斜杠 |
| `XV_DATA` | 事先创建的私有、可写数据目录，位于静态资源目录之外 |
| `XV_PASSWORD_HASH` | 通过 Werkzeug 的 `generate_password_hash` 生成的密码哈希 |
| `XV_SECRET` | 随机生成并持久保管的签名密钥，各进程使用相同值 |

在虚拟环境中可以用以下命令生成密码哈希和签名密钥。请通过部署平台的私密配置传入，不要提交到 Git。

```sh
.venv/bin/python -c 'from getpass import getpass; from werkzeug.security import generate_password_hash; print(generate_password_hash(getpass()))'
.venv/bin/python -c 'import secrets; print(secrets.token_urlsafe(48))'
```

在 Linux 上设置好环境变量后，可运行 `.venv/bin/gunicorn --bind 127.0.0.1:18796 --threads 4 server:app`。在同机 HTTPS 反向代理上保留整个 `/xvideo/` 路径前缀，覆盖客户端提供的 `X-Real-IP`，按可信连接信息设置真实来源 IP。手机浏览器打开自己的域名加 `/xvideo/`。仅向可信用户开放，修改密码后还需使已有会话失效。

## 离线测试

以下命令在 `mobile/web` 下运行。Python 测试使用临时数据库和模拟响应。两项脚本语法检查需要 Node.js。

```sh
.venv/bin/python -m unittest -v test_web
node --check static/app.js
node --check ../harmony/entry/src/main/resources/rawfile/export.js
```

真机请分别试用单视频、多视频、ZIP、取消后重试和网络切换，记录浏览器版本、保存结果及失败提示。[鸿蒙工程说明](harmony/README.md)列出了端侧待验证项。

原创部分遵循[项目许可](../LICENSE)。ZIP 功能使用 [fflate](https://github.com/101arrowz/fflate)，其 [MIT 许可](web/static/fflate.LICENSE)随源码保留。
