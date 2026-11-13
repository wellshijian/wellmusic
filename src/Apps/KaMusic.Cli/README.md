# WELL MUSIC CLI 终端播放器

WELL MUSIC CLI 是轻量级全平台终端 TUI 音乐播放器，内置差量渲染与多协议终端图片引擎，支持 KRC 逐字歌词、实时音频频谱可视化与多端登录态共享。

## 获取与运行

前往 [GitHub Releases](https://github.com/wellshijian/wellmusic/releases) 下载对应平台发行包，或使用 .NET SDK 从源码运行：

```bash
dotnet run --project src/Apps/KaMusic.Cli/KaMusic.Cli.csproj
```

自检诊断：

```bash
dotnet run --project src/Apps/KaMusic.Cli/KaMusic.Cli.csproj -- --self-test
```
