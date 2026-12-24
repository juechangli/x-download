# HarmonyOS 手机工程 · 待编译和真机验证

当前是 HarmonyOS Stage 工程，目标为 HarmonyOS 5.0.0（API 12）手机。ArkWeb 加载自托管的网页，文件保存通过 DocumentViewPicker 选择位置。工程需要联网，尚未提供签名或可安装的 HAP。

## 开始开发

1. 按[手机端说明](../README.md)部署自己控制的 HTTPS 服务，先在手机浏览器验证登录和下载。
2. 在下列两个文件里把 `https://example.invalid/xvideo/harmony/` 一并改为自己的完整页面地址。保留末尾的斜杠，两个地址须完全相同。请保留对可信页面的校验。
   - `entry/src/main/ets/pages/Index.ets`
   - `entry/src/main/resources/rawfile/export.js`
3. 用 DevEco Studio 打开当前目录，安装对应 SDK，同步依赖。将 `AppScope/app.json5` 的包名调整为自己的标识，在本机配置调试签名。
4. 编译 entry 模块并在真机测试。请记录 DevEco Studio 和 SDK 版本、设备型号以及编译或运行结果。

## 欢迎补充

- [ ] 验证登录、选择单个 MP4 和批量 ZIP 保存，核对文件大小和可播放性。
- [ ] 测试取消选择后重试、重复文件名、存储不足和大文件内存占用。
- [ ] 测试网络失败后切换中转、切到后台后恢复以及下载历史一致性。

请向 `codex/mobile` 提交改动，提交前恢复示例地址，移除个人签名配置和本地路径。更多任务见[开发计划](../../MOBILE.md)。
