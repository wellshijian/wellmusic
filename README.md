<div align="center">
  <img src="src/Apps/KugouAvaloniaPlayer/Assets/wellmusic-logo.png" alt="WELL MUSIC Logo" width="128" />

  <h1>WELL MUSIC</h1>

  <p>
    <a href="https://dotnet.microsoft.com"><img src="https://img.shields.io/badge/.NET-10.0-blue.svg" alt=".NET 10.0" /></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg" alt="License: MIT" /></a>
    <a href="https://github.com/wellshijian/wellmusic/releases"><img src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-brightgreen.svg" alt="Platform" /></a>
    <a href="https://github.com/wellshijian/wellmusic/releases"><img src="https://img.shields.io/github/v/release/wellshijian/wellmusic" alt="Release" /></a>
  </p>

  <p>
    <a href="https://github.com/wellshijian/wellmusic/releases">下载安装</a>
    ·
    <a href="https://github.com/wellshijian/wellmusic/issues">问题反馈</a>
    ·
    <a href="#核心功能">功能特性</a>
  </p>
</div>

轻量级跨平台桌面音乐播放器，基于 **.NET 10 + Avalonia** 原生桌面架构打造，内置多节点国内高速更新通道与完整本地/在线音乐播放体验。

## 下载与更新

前往 [GitHub Releases](https://github.com/wellshijian/wellmusic/releases) 获取各平台安装与便携包：

- **Windows x64**：`wellmusic-Setup.exe`（安装版）/ `wellmusic-win-x64-Portable.zip`（便携版）
- **Linux x64**：`wellmusic-linux-x64.AppImage`
- **macOS arm64 / x64**：`wellmusic-mac-arm64-Setup.pkg` / `.app.zip`

应用内置多节点国内镜像高速升级通道（6 秒超时无感切换并保留官方 SHA-256 哈希校验），无需额外代理即可在应用内完成检查更新与一键升级。

## 核心功能

- 在线账号登录、每日推荐、排行榜、歌单、歌手与高清音质切换
- 本地音乐库导入、本地歌单管理及 Jellyfin 私有媒体库接入
- 桌面歌词浮窗与 Windows 任务栏歌词联动
- 实时频谱动效、10 段均衡器与平滑音频过渡
- 全平台系统托盘、系统媒体控制（SMTC / MPRIS / NowPlaying）与单实例激活

## 本地构建

```bash
dotnet restore wellmusic.slnx
python scripts/build_config.py
dotnet build wellmusic.slnx -c Release
```

## 更新日志

### v5.2.13

- 完成 WELL MUSIC 品牌视觉、图标与独立数据目录定制
- 新增应用内多节点国内高速镜像更新模块（6 秒自动故障转移 + 官方 SHA-256 校验）
- 优化设置关于页发行说明实时拉取通道
- 统一桌面端、任务栏歌词进程与 CLI 终端播放器标识配置
- 优化音频设备锁与停播状态锁释放机制，修复长时间播放与切歌时状态锁残留导致的播放假死问题

## 免责声明

本软件仅供个人学习与技术研究使用，所有在线音乐内容版权归原平台及版权方所有，请勿用于商业用途。
