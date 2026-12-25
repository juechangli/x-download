# 桌面发行包中的第三方软件

GodLin 的非商业许可仅适用于本项目的原创部分。第三方组件保留各自的许可。随包提供的许可文本位于licenses 目录。

## Qt 和 Python 绑定

本包动态加载 Qt 6.9.2、PySide6 Essentials 6.9.2 和 Shiboken6 6.9.2，使用 LGPL 3.0，版权归 The Qt Company Ltd. 和相应贡献者所有。参见 LGPL-3.0.txt 和 GPL-3.0.txt。未修改这些库的源代码。允许按 LGPL 修改、替换库以及为调试这些修改进行逆向工程。

以下为对应版本的上游源码下载地址。

- [Qt Base](https://download.qt.io/archive/qt/6.9/6.9.2/submodules/qtbase-everywhere-src-6.9.2.tar.xz)
- [Qt SVG](https://download.qt.io/archive/qt/6.9/6.9.2/submodules/qtsvg-everywhere-src-6.9.2.tar.xz)
- [Qt Image Formats](https://download.qt.io/archive/qt/6.9/6.9.2/submodules/qtimageformats-everywhere-src-6.9.2.tar.xz)
- [PySide6 和 Shiboken6](https://download.qt.io/official_releases/QtForPython/pyside6/PySide6-6.9.2-src/pyside-setup-everywhere-src-6.9.2.tar.xz)

macOS 动态库位于应用的 Contents/Frameworks，Windows 动态库位于安装目录下的 _internal。可用 v1.1.0 源码创建独立 Python 环境，安装兼容的自编译 Qt 和 Python 绑定替换原依赖，再按 README 从源码构建。

## 其他依赖

- Python 3.12.10，Python Software Foundation 及贡献者，详见 Python.txt。
- PyInstaller 引导程序，详见 PyInstaller.txt，含分发例外条款。
- certifi 提供的 Mozilla CA 证书集合，详见 certifi.txt。[证书源码](https://github.com/certifi/python-certifi/tree/2026.11.20)
- OpenSSL，详见 OpenSSL.txt。SQLite 属于公有领域。
