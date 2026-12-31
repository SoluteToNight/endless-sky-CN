# Endless Sky（无尽星空）

[English](README.md) · 简体中文

这是 Endless Sky 上游 README 的简体中文译文。下文「原版游戏」中的安装地址和系统要求适用于上游游戏，并非本项目汉化制品的兼容性承诺。

## 简体中文版

在[本项目发布页](https://github.com/SoluteToNight/endless-sky-CN/releases)选择稳定版或滚动测试版。安装前请备份存档，并确认译文包、客户端与游戏版本相符。

- **Windows x64 完整版**：选用便携包或安装程序，内置支持中文的游戏引擎、字体与译文。安装文件请以对应版本发布页为准，不在原版安装目录上直接混装。
- **Windows 原版或 Steam 版**：若已安装农科院葡萄猪的 `winmm.dll` v7.3.x 汉化插件，下载对应版本的 `-winmm-Chinese.zip`，将文件改名为 `Chinese.zip`，放入游戏目录。此词库不含插件。
- **独立数据包**：`-data.zip` 仅适用于上游提交与发布清单一致的 CJK 中文引擎，不能直接作为普通插件装入原版。
- **Android**：如该版本的发布页列出 APK，请按其中的版本、签名和安装说明操作；不要将 Windows 数据包当成 APK。

汉化：园丁号（SoluteToNight）。`winmm.dll` 插件作者：农科院葡萄猪。QQ 交流群：619684526。

## 原版游戏

探索其他星系。通过贸易、运送乘客或完成任务赚取资金，用积蓄购买性能更好的飞船，或升级现有飞船的武器和引擎。消灭海盗，在内战中选择自己的阵营。又或者，离开人类星域，期待遇见友善的外星人，而他们的文明或许比你自己的更为开化……

------

Endless Sky 是一款沙盒式太空探索游戏，与 Elite、Escape Velocity 或 Star Control 类似。起初，你只是一艘小型飞船的船长，之后要做什么，完全由你决定。游戏包含一条主要剧情线和许多支线任务，你既可以体验剧情，也可以独自闯荡银河，成为商人、赏金猎人或探索者。

详情请参阅[玩家手册](https://github.com/endless-sky/endless-sky/wiki/PlayersManual)，也可前往[官方网站](https://endless-sky.github.io/)浏览游戏截图和不定期发布的博客文章。

### 安装游戏

Endless Sky 的官方版本可通过 [GitHub](https://github.com/endless-sky/endless-sky/releases/latest) 直接下载，也可在 [Steam](https://store.steampowered.com/app/404410/Endless_Sky/)、[GOG](https://gog.com/game/endless_sky) 和 [Flathub](https://flathub.org/apps/details/io.github.endless_sky.endless_sky) 获取。其他软件包管理器可能也提供本游戏，但其中的版本未必是最新版本。

### 系统要求

Endless Sky 的系统要求很低，大多数设备都能运行本游戏。最主要的限制可能在于设备需要支持 OpenGL 3。

| 硬件 | 最低要求 | 推荐配置 |
|---|---:|---:|
| 内存 | 750 MB | 2 GB |
| 图形接口 | OpenGL 2.0* | OpenGL 3.0 |
| 屏幕分辨率 | 1024×768 | 1920×1080 |
| 可用存储空间 | 400 MB | 1.5 GB |

\* 仅支持 OpenGL 2 的设备需使用[自定义着色器](https://github.com/endless-sky/endless-sky/wiki/CreatingPlugins#shaders)。

| 操作系统 | 最低版本 |
|---|---|
| Linux | 任意现代发行版（相当于 Ubuntu 20.04） |
| macOS | 10.15 |
| Windows | XP（5.1） |

Endless Sky 也可能在其他操作系统上运行，但这些系统不在官方支持范围内。

### 从源代码构建

项目开发使用 [CMake](https://cmake.org) 完成编译。多数常见的集成开发环境（IDE）均可通过各自的 CMake 集成功能支持本项目。

完整的构建与安装步骤请参阅[构建说明](docs/readme-developer.md)。

### 参与贡献

Endless Sky 是一款自由开源游戏，凝聚了许多贡献者的心血。项目目前最需要的是美术资源、剧情和其他文本创作，同时也制定了较为灵活的[开发路线图](https://github.com/endless-sky/endless-sky/wiki/DevelopmentRoadmap)。有意[参与贡献](docs/CONTRIBUTING.md)的朋友，可以先阅读[项目 Wiki](https://github.com/endless-sky/endless-sky/wiki)，并在[社区运营的 Discord](https://discord.gg/ZeuASSx) 中交流。习惯使用 Steam 的玩家也可前往其[讨论区](https://steamcommunity.com/app/404410/discussions/)，或使用 GitHub 的[讨论区](https://github.com/endless-sky/endless-sky/discussions)。

Endless Sky 曾以 [Google Groups](https://groups.google.com/g/endless-sky) 作为主要讨论及开发平台，但由于非项目方所能控制的原因，该平台现已无法供新用户访问，因此不再使用。

### 许可证

Endless Sky 是一款自由开源游戏。[源代码](https://github.com/endless-sky/endless-sky/)采用 GPL v3 许可证发布；全部美术资源或属于公有领域，或按各种知识共享（Creative Commons）许可证及其他同样宽松的许可证发布。各项美术资源的具体版权状态请参阅[版权文件](https://github.com/endless-sky/endless-sky/blob/master/copyright)。
