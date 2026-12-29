#!/usr/bin/env python3
"""
WELL MUSIC 构建集成与品牌配置脚本。

功能说明：
1. 根据 version.json 与参数计算发布版本号（幂等递增补丁号，确保触发应用内在线更新）。
2. 从 assets/brand/icon.ico 同步生成全部尺寸的图标资源（ICO / PNG / WebP）。
3. 统一应用显示名称、程序包名、进程名、数据目录、日志前缀、系统媒体标识及附属组件命名。
4. 注入多节点国内高速 GitHub 镜像加速通道与 6 秒超时无感切换逻辑（保留 Velopack 官方 SHA-256 校验）。
5. 可在本地及 CI 环境重复幂等执行，保持构建配置一致性。
"""

from __future__ import annotations

import argparse
import io
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import Iterable

from PIL import Image

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

REPO_ROOT = Path(__file__).resolve().parent.parent
VERSION_FILE = REPO_ROOT / "version.json"
BRAND_ICON_SRC = REPO_ROOT / "assets" / "brand" / "icon.ico"

APP_DISPLAY_NAME = "WELL MUSIC"
PACKAGE_ID = "wellmusic"
AUTHOR_NAME = "WELL"
REPO_SLUG = "wellshijian/wellmusic"
REPO_URL = f"https://github.com/{REPO_SLUG}"
TASKBAR_LYRICS_EXE = "wellmusic-taskbar-lyrics.exe"
WAYLAND_LYRICS_BIN = "wellmusic-wayland-lyrics"
CLI_DISPLAY_NAME = "WELL MUSIC"
CLI_BIN_NAME = "wellmusic-cli"

MIRROR_NODES = [
    ("国内加速节点 1 (gh-proxy)", "https://gh-proxy.com/"),
    ("国内加速节点 2 (ghfast)", "https://ghfast.top/"),
    ("国内加速节点 3 (v6.gh-proxy)", "https://v6.gh-proxy.com/"),
    ("国内加速节点 4 (ghproxy)", "https://ghproxy.net/"),
    ("国内加速节点 5 (wget.la)", "https://wget.la/"),
    ("GitHub 官方直连", ""),
]


def parse_semver(ver: str) -> tuple[int, int, int]:
    cleaned = ver.strip().lstrip("vV").split("-", 1)[0]
    parts = [int(x) for x in cleaned.split(".") if x.isdigit()]
    while len(parts) < 3:
        parts.append(0)
    return (parts[0], parts[1], parts[2])


def format_semver(t: tuple[int, int, int]) -> str:
    return f"{t[0]}.{t[1]}.{t[2]}"


def resolve_version(
    base_version_arg: str | None,
    explicit_version_arg: str | None,
    bump_patch: bool,
) -> tuple[str, str]:
    data = {"base_version": "4.2.4", "version": "4.2.5"}
    if VERSION_FILE.exists():
        data.update(json.loads(VERSION_FILE.read_text(encoding="utf-8")))

    base_ver = format_semver(parse_semver(base_version_arg or data["base_version"]))
    current_ver = format_semver(parse_semver(data["version"]))

    if explicit_version_arg:
        target_ver = format_semver(parse_semver(explicit_version_arg))
    else:
        b = parse_semver(base_ver)
        c = parse_semver(current_ver)
        candidate = (b[0], b[1], b[2] + 1)
        if c > candidate:
            target_t = (c[0], c[1], c[2] + (1 if bump_patch else 0))
        elif bump_patch:
            target_t = (candidate[0], candidate[1], candidate[2] + 1)
        else:
            target_t = candidate
        target_ver = format_semver(target_t)

    VERSION_FILE.write_text(
        json.dumps({"base_version": base_ver, "version": target_ver}, indent=2) + "\n",
        encoding="utf-8",
    )
    return base_ver, target_ver


def write_bytes_if_changed(path: Path, data: bytes) -> bool:
    if path.exists() and path.read_bytes() == data:
        return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return True


def sync_icons() -> list[str]:
    if not BRAND_ICON_SRC.exists():
        raise FileNotFoundError(f"未找到品牌图标源文件: {BRAND_ICON_SRC}")

    changed: list[str] = []
    assets_dir = REPO_ROOT / "src" / "Apps" / "KugouAvaloniaPlayer" / "Assets"
    docs_icons_dir = REPO_ROOT / "docs" / "branding" / "icons"
    assets_dir.mkdir(parents=True, exist_ok=True)
    docs_icons_dir.mkdir(parents=True, exist_ok=True)

    with Image.open(BRAND_ICON_SRC) as im:
        rgba = im.convert("RGBA")
        ico_sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]

        ico_buf = io.BytesIO()
        rgba.save(ico_buf, format="ICO", sizes=ico_sizes)
        ico_bytes = ico_buf.getvalue()
        for ico_target in [assets_dir / "wellmusic.ico", docs_icons_dir / "wellmusic.ico"]:
            if write_bytes_if_changed(ico_target, ico_bytes):
                changed.append(str(ico_target.relative_to(REPO_ROOT)))

        logo_512 = rgba.resize((512, 512), Image.Resampling.LANCZOS)
        png_buf = io.BytesIO()
        logo_512.save(png_buf, format="PNG")
        png_target = assets_dir / "wellmusic-logo.png"
        if write_bytes_if_changed(png_target, png_buf.getvalue()):
            changed.append(str(png_target.relative_to(REPO_ROOT)))

        webp_buf = io.BytesIO()
        logo_512.save(webp_buf, format="WEBP", quality=95, method=6)
        webp_target = assets_dir / "wellmusic-logo.webp"
        if write_bytes_if_changed(webp_target, webp_buf.getvalue()):
            changed.append(str(webp_target.relative_to(REPO_ROOT)))

    legacy_icons = [
        assets_dir / "ka-music.ico",
        assets_dir / "Test.ico",
        assets_dir / "ka-logo.png",
        assets_dir / "ka-logo.webp",
        docs_icons_dir / "ka-music.ico",
    ]
    for p in legacy_icons:
        if p.exists():
            p.unlink()
            changed.append(f"removed:{p.relative_to(REPO_ROOT)}")

    return changed


def write_if_changed(path: Path, content: str) -> bool:
    if path.exists():
        old = path.read_text(encoding="utf-8")
        if old == content:
            return False
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content, encoding="utf-8", newline="\n")
    return True


def replace_in_file(path: Path, replacements: Iterable[tuple[str, str]], regex_subs: Iterable[tuple[str, str]] = ()) -> bool:
    if not path.exists():
        return False
    original = path.read_text(encoding="utf-8")
    updated = original
    for old, new in replacements:
        updated = updated.replace(old, new)
    for pattern, repl in regex_subs:
        updated = re.sub(pattern, repl, updated, flags=re.MULTILINE)
    if updated == original:
        return False
    path.write_text(updated, encoding="utf-8", newline="\n")
    return True


def write_mirror_failover_client() -> bool:
    nodes_cs = ",\n".join(
        f'        new("{name}", "{prefix}")' for name, prefix in MIRROR_NODES
    )
    content = f"""using System;
using System.Collections.Generic;
using System.Net.Http;
using System.Net.Http.Headers;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Extensions.Logging;

namespace KugouAvaloniaPlayer.Services;

/// <summary>
/// 多节点高速网络故障转移工具：支持连接与响应超时 6 秒自动无感切换。
/// </summary>
public static class MirrorFailoverClient
{{
    public sealed record MirrorNode(string Name, string Prefix);

    public static readonly TimeSpan NodeTimeout = TimeSpan.FromSeconds(6);

    public static readonly MirrorNode[] DefaultNodes =
    [
{nodes_cs}
    ];

    public static IReadOnlyList<(string NodeName, string Url)> BuildCandidateUrls(string url)
    {{
        if (!url.StartsWith("https://github.com/", StringComparison.OrdinalIgnoreCase) &&
            !url.StartsWith("https://raw.githubusercontent.com/", StringComparison.OrdinalIgnoreCase))
        {{
            return [("直连", url)];
        }}

        var list = new List<(string, string)>(DefaultNodes.Length);
        foreach (var node in DefaultNodes)
        {{
            list.Add((node.Name, string.IsNullOrEmpty(node.Prefix) ? url : node.Prefix + url));
        }}

        return list;
    }}

    public static HttpRequestMessage CreateRequest(string url, IDictionary<string, string>? headers = null)
    {{
        var request = new HttpRequestMessage(HttpMethod.Get, url);
        request.Headers.UserAgent.ParseAdd("WELL-MUSIC/1.0");
        if (headers is not null)
        {{
            foreach (var kv in headers)
            {{
                request.Headers.TryAddWithoutValidation(kv.Key, kv.Value);
            }}
        }}

        return request;
    }}

    public static void EnsureNotHtmlError(HttpResponseMessage response, string url)
    {{
        var mediaType = response.Content.Headers.ContentType?.MediaType;
        if (!string.IsNullOrWhiteSpace(mediaType) &&
            mediaType.Contains("html", StringComparison.OrdinalIgnoreCase) &&
            !url.EndsWith(".html", StringComparison.OrdinalIgnoreCase))
        {{
            throw new InvalidOperationException($"节点返回无效 HTML 响应 ({{mediaType}})");
        }}
    }}

    public static async Task<string?> FetchStringWithFailoverAsync(
        HttpClient client,
        string url,
        ILogger? logger = null,
        CancellationToken cancellationToken = default)
    {{
        foreach (var (nodeName, candidateUrl) in BuildCandidateUrls(url))
        {{
            try
            {{
                using var request = new HttpRequestMessage(HttpMethod.Get, candidateUrl);
                request.Headers.UserAgent.ParseAdd("WELL-MUSIC/1.0");
                request.Headers.Accept.Add(new MediaTypeWithQualityHeaderValue("application/json"));

                using var cts = CancellationTokenSource.CreateLinkedTokenSource(cancellationToken);
                cts.CancelAfter(NodeTimeout);

                using var response = await client.SendAsync(
                    request,
                    HttpCompletionOption.ResponseHeadersRead,
                    cts.Token).ConfigureAwait(false);
                if (!response.IsSuccessStatusCode)
                    continue;

                var contentType = response.Content.Headers.ContentType?.MediaType;
                if (!string.IsNullOrWhiteSpace(contentType) &&
                    contentType.Contains("html", StringComparison.OrdinalIgnoreCase))
                    continue;

                return await response.Content.ReadAsStringAsync(cts.Token).ConfigureAwait(false);
            }}
            catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
            {{
                throw;
            }}
            catch (Exception ex)
            {{
                logger?.LogDebug("镜像通道 [{{Node}}] 超时或不可用: {{Message}}", nodeName, ex.Message);
            }}
        }}

        return null;
    }}
}}
"""
    target = REPO_ROOT / "src" / "Libraries" / "KaMusic.AvaloniaCore" / "Services" / "MirrorFailoverClient.cs"
    return write_if_changed(target, content)


def write_mirror_downloader() -> bool:
    content = """using System;
using System.Collections.Generic;
using System.IO;
using System.Net.Http;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Extensions.Logging;
using Velopack.Sources;

namespace KugouAvaloniaPlayer.Services;

/// <summary>
/// 多节点高速下载器：支持连接与响应超时 6 秒自动无感切换，保留 Velopack 原生 SHA-256 校验。
/// </summary>
internal sealed class GitHubMirrorDownloader : IFileDownloader
{
    private static readonly SocketsHttpHandler SharedHandler = new()
    {
        ConnectTimeout = MirrorFailoverClient.NodeTimeout,
        PooledConnectionLifetime = TimeSpan.FromMinutes(2),
        AllowAutoRedirect = true,
        MaxAutomaticRedirections = 10
    };

    private static readonly HttpClient SharedClient = new(SharedHandler)
    {
        Timeout = Timeout.InfiniteTimeSpan
    };

    private readonly ILogger? _logger;

    public GitHubMirrorDownloader(ILogger? logger = null)
    {
        _logger = logger;
    }

    public async Task DownloadFile(
        string url,
        string targetFile,
        Action<int> progress,
        IDictionary<string, string>? headers = null,
        double timeout = 30,
        CancellationToken cancelToken = default)
    {
        var targetDir = Path.GetDirectoryName(targetFile);
        if (!string.IsNullOrWhiteSpace(targetDir))
            Directory.CreateDirectory(targetDir);

        var tempFile = targetFile + ".tmp";
        var candidates = MirrorFailoverClient.BuildCandidateUrls(url);
        Exception? lastException = null;

        foreach (var (nodeName, candidateUrl) in candidates)
        {
            try
            {
                using var request = MirrorFailoverClient.CreateRequest(candidateUrl, headers);
                using var headerCts = CancellationTokenSource.CreateLinkedTokenSource(cancelToken);
                headerCts.CancelAfter(MirrorFailoverClient.NodeTimeout);

                using var response = await SharedClient.SendAsync(
                    request,
                    HttpCompletionOption.ResponseHeadersRead,
                    headerCts.Token).ConfigureAwait(false);
                response.EnsureSuccessStatusCode();
                MirrorFailoverClient.EnsureNotHtmlError(response, candidateUrl);

                var totalBytes = response.Content.Headers.ContentLength ?? -1L;
                await using var netStream = await response.Content.ReadAsStreamAsync(headerCts.Token).ConfigureAwait(false);
                await using (var fs = new FileStream(tempFile, FileMode.Create, FileAccess.Write, FileShare.None, 81920, useAsync: true))
                {
                    var buffer = new byte[81920];
                    long readTotal = 0;
                    var lastPercent = -1;

                    while (true)
                    {
                        using var readCts = CancellationTokenSource.CreateLinkedTokenSource(cancelToken);
                        readCts.CancelAfter(MirrorFailoverClient.NodeTimeout);
                        var bytesRead = await netStream.ReadAsync(buffer.AsMemory(0, buffer.Length), readCts.Token).ConfigureAwait(false);
                        if (bytesRead <= 0)
                            break;

                        await fs.WriteAsync(buffer.AsMemory(0, bytesRead), cancelToken).ConfigureAwait(false);
                        readTotal += bytesRead;

                        if (totalBytes > 0)
                        {
                            var percent = (int)Math.Clamp(readTotal * 100L / totalBytes, 0, 100);
                            if (percent != lastPercent)
                            {
                                lastPercent = percent;
                                progress?.Invoke(percent);
                            }
                        }
                    }
                }

                if (File.Exists(targetFile))
                    File.Delete(targetFile);
                File.Move(tempFile, targetFile);
                progress?.Invoke(100);
                _logger?.LogInformation("下载通道命中 [{Node}]: {Url}", nodeName, candidateUrl);
                return;
            }
            catch (OperationCanceledException) when (cancelToken.IsCancellationRequested)
            {
                SafeDelete(tempFile);
                throw;
            }
            catch (Exception ex)
            {
                SafeDelete(tempFile);
                lastException = ex;
                _logger?.LogWarning("下载通道 [{Node}] 不可用或超时，自动切换下一节点: {Reason}", nodeName, ex.Message);
            }
        }

        throw new HttpRequestException($"所有下载通道均不可用: {url}", lastException);
    }

    public async Task<byte[]> DownloadBytes(
        string url,
        IDictionary<string, string>? headers = null,
        double timeout = 30)
    {
        var candidates = MirrorFailoverClient.BuildCandidateUrls(url);
        Exception? lastException = null;

        foreach (var (nodeName, candidateUrl) in candidates)
        {
            try
            {
                using var request = MirrorFailoverClient.CreateRequest(candidateUrl, headers);
                using var cts = new CancellationTokenSource(MirrorFailoverClient.NodeTimeout);
                using var response = await SharedClient.SendAsync(
                    request,
                    HttpCompletionOption.ResponseHeadersRead,
                    cts.Token).ConfigureAwait(false);
                response.EnsureSuccessStatusCode();
                MirrorFailoverClient.EnsureNotHtmlError(response, candidateUrl);

                var data = await response.Content.ReadAsByteArrayAsync(cts.Token).ConfigureAwait(false);
                _logger?.LogInformation("资源校验通过 [{Node}]: {Url}", nodeName, candidateUrl);
                return data;
            }
            catch (Exception ex)
            {
                lastException = ex;
                _logger?.LogWarning("通道 [{Node}] 请求失败，切换下一节点: {Reason}", nodeName, ex.Message);
            }
        }

        throw new HttpRequestException($"所有下载通道均不可用: {url}", lastException);
    }

    public async Task<string> DownloadString(
        string url,
        IDictionary<string, string>? headers = null,
        double timeout = 30)
    {
        var bytes = await DownloadBytes(url, headers, timeout).ConfigureAwait(false);
        return Encoding.UTF8.GetString(bytes);
    }

    private static void SafeDelete(string path)
    {
        try
        {
            if (File.Exists(path))
                File.Delete(path);
        }
        catch
        {
            // 忽略临时文件清理异常
        }
    }
}
"""
    target = REPO_ROOT / "src" / "Apps" / "KugouAvaloniaPlayer" / "Services" / "GitHubMirrorDownloader.cs"
    return write_if_changed(target, content)


def patch_update_and_release_services() -> list[str]:
    changed: list[str] = []

    app_update = REPO_ROOT / "src" / "Apps" / "KugouAvaloniaPlayer" / "Services" / "AppUpdateService.cs"
    if app_update.exists():
        txt = app_update.read_text(encoding="utf-8")
        new_txt = re.sub(
            r'private const string GitHubRepositoryUrl = "[^"]+";',
            f'private const string GitHubRepositoryUrl = "{REPO_URL}";',
            txt,
        )
        new_txt = re.sub(
            r'private const string (?:GiteeReleaseBaseUrl|CloudflareR2ReleaseBaseUrl|AcceleratedReleaseBaseUrl) = "[^"]+";',
            f'private const string AcceleratedReleaseBaseUrl = "{REPO_URL}/releases/latest/download/";',
            new_txt,
        )
        new_candidates_block = (
            '            var mirrorDownloader = new GitHubMirrorDownloader(logger);\n'
            '            var candidates = new[]\n'
            '            {\n'
            '                new UpdateSourceCandidate(\n'
            '                    "国内高速加速",\n'
            '                    new UpdateManager(new SimpleWebSource(AcceleratedReleaseBaseUrl, mirrorDownloader)),\n'
            '                    Priority: 1),\n'
            '                new UpdateSourceCandidate(\n'
            '                    "GitHub 官方源",\n'
            '                    new UpdateManager(new GithubSource(GitHubRepositoryUrl, null, false, mirrorDownloader)),\n'
            '                    Priority: 0)\n'
            '            };'
        )
        new_txt = re.sub(
            r'[ \t]*(?:var mirrorDownloader = new GitHubMirrorDownloader\(logger\);\s*)?var candidates = new\[\]\s*\{.*?\n[ \t]*\};',
            new_candidates_block,
            new_txt,
            count=1,
            flags=re.DOTALL,
        )
        if new_txt != txt:
            app_update.write_text(new_txt, encoding="utf-8", newline="\n")
            changed.append(str(app_update.relative_to(REPO_ROOT)))

    gh_rel = REPO_ROOT / "src" / "Libraries" / "KaMusic.AvaloniaCore" / "Services" / "GitHubReleaseService.cs"
    if gh_rel.exists():
        txt = gh_rel.read_text(encoding="utf-8")
        new_txt = re.sub(
            r'private const string ReleasesApi = "[^"]+";',
            f'private const string ReleasesApi = "https://api.github.com/repos/{REPO_SLUG}/releases";',
            txt,
        )
        if "ReleaseNotesFeedUrl" not in new_txt:
            new_txt = new_txt.replace(
                f'private const string ReleasesApi = "https://api.github.com/repos/{REPO_SLUG}/releases";',
                f'private const string ReleasesApi = "https://api.github.com/repos/{REPO_SLUG}/releases";\n'
                f'    private const string ReleaseNotesFeedUrl = "{REPO_URL}/releases/latest/download/release-notes.json";',
                1,
            )
        else:
            new_txt = re.sub(
                r'private const string ReleaseNotesFeedUrl = "[^"]+";',
                f'private const string ReleaseNotesFeedUrl = "{REPO_URL}/releases/latest/download/release-notes.json";',
                new_txt,
            )
        new_txt = new_txt.replace('$"KA-Music/{appVersion}"', '$"WELL-MUSIC/{appVersion}"')
        if "FetchStringWithFailoverAsync" not in new_txt:
            old_fetch = (
                '            var fetchCount = Math.Clamp(count * 3, count, 30);\n'
                '            using var client = httpClientFactory.CreateClient(nameof(GitHubReleaseService));\n'
                '            using var doc = await GetReleaseFeedAsync(client, "1.0", fetchCount, cancellationToken);\n'
                '            if (doc.RootElement.ValueKind != JsonValueKind.Array)\n'
                '                return [];\n'
                '\n'
                '            return ParseReleaseFeed(doc.RootElement, count);'
            )
            new_fetch = (
                '            var fetchCount = Math.Clamp(count * 3, count, 30);\n'
                '            using var client = httpClientFactory.CreateClient(nameof(GitHubReleaseService));\n'
                '            var mirrorJson = await MirrorFailoverClient.FetchStringWithFailoverAsync(\n'
                '                client,\n'
                '                ReleaseNotesFeedUrl,\n'
                '                logger,\n'
                '                cancellationToken);\n'
                '            if (!string.IsNullOrWhiteSpace(mirrorJson))\n'
                '            {\n'
                '                using var mirrorDoc = JsonDocument.Parse(mirrorJson);\n'
                '                if (mirrorDoc.RootElement.ValueKind == JsonValueKind.Array)\n'
                '                {\n'
                '                    var mirrorReleases = ParseReleaseFeed(mirrorDoc.RootElement, count);\n'
                '                    if (mirrorReleases.Count > 0)\n'
                '                        return mirrorReleases;\n'
                '                }\n'
                '            }\n'
                '\n'
                '            using var doc = await GetReleaseFeedAsync(client, "1.0", fetchCount, cancellationToken);\n'
                '            if (doc.RootElement.ValueKind != JsonValueKind.Array)\n'
                '                return [];\n'
                '\n'
                '            return ParseReleaseFeed(doc.RootElement, count);'
            )
            new_txt = new_txt.replace(old_fetch, new_fetch, 1)
        if new_txt != txt:
            gh_rel.write_text(new_txt, encoding="utf-8", newline="\n")
            changed.append(str(gh_rel.relative_to(REPO_ROOT)))

    return changed


def configure_desktop_app(target_version: str) -> list[str]:
    changed: list[str] = []
    app_dir = REPO_ROOT / "src" / "Apps" / "KugouAvaloniaPlayer"

    # 1. 重命名 Windows 任务栏歌词原生进程
    native_dir = app_dir / "Native"
    old_taskbar = native_dir / "KugouTaskbarLyrics.exe"
    new_taskbar = native_dir / TASKBAR_LYRICS_EXE
    if old_taskbar.exists():
        if new_taskbar.exists():
            old_taskbar.unlink()
        else:
            old_taskbar.rename(new_taskbar)
        changed.append(str(new_taskbar.relative_to(REPO_ROOT)))

    # 2. 更新主项目 csproj
    csproj = app_dir / "KugouAvaloniaPlayer.csproj"
    if replace_in_file(
        csproj,
        replacements=[
            ("<AssemblyName>KugouAvaloniaPlayer</AssemblyName>", f"<AssemblyName>{PACKAGE_ID}</AssemblyName>"),
            ("<PackageId>KugouAvaloniaPlayer</PackageId>", f"<PackageId>{PACKAGE_ID}</PackageId>"),
            ("<ApplicationIcon>Assets\\ka-music.ico</ApplicationIcon>", "<ApplicationIcon>Assets\\wellmusic.ico</ApplicationIcon>"),
            ('<Content Include="Assets\\*.ico" CopyToOutputDirectory="PreserveNewest" />', '<Content Include="Assets\\wellmusic.ico" CopyToOutputDirectory="PreserveNewest" />'),
            ("KugouTaskbarLyrics.exe", TASKBAR_LYRICS_EXE),
            ("kugou-wayland-lyrics", WAYLAND_LYRICS_BIN),
        ],
        regex_subs=[
            (
                r'(<PackageId>[^<]+</PackageId>\s*)(?:<RootNamespace>[^<]+</RootNamespace>\s*)?',
                f'<PackageId>{PACKAGE_ID}</PackageId>\n        <RootNamespace>KugouAvaloniaPlayer</RootNamespace>\n        <Product>{APP_DISPLAY_NAME}</Product>\n        <Title>{APP_DISPLAY_NAME}</Title>\n        <Authors>{AUTHOR_NAME}</Authors>\n        <Company>{AUTHOR_NAME}</Company>\n        ',
            ) if "<Product>" not in csproj.read_text(encoding="utf-8") else (r"$^", ""),
            (
                r"<Version Condition=\"'\$\(BUILD_VERSION\)' == ''\">[^<]+</Version>",
                f"<Version Condition=\"'$(BUILD_VERSION)' == ''\">{target_version}</Version>",
            ),
        ],
    ):
        changed.append(str(csproj.relative_to(REPO_ROOT)))

    # 3. 全量统一 avares:// 资源路径、图标文件名与展示名称
    core_avalonia_dir = REPO_ROOT / "src" / "Libraries" / "KaMusic.AvaloniaCore"
    for scan_root in (app_dir, core_avalonia_dir):
        if not scan_root.exists():
            continue
        for ext in ("*.axaml", "*.cs"):
            for f in scan_root.rglob(ext):
                if any(part in {"bin", "obj"} for part in f.parts):
                    continue
                if replace_in_file(
                    f,
                    [
                        ("avares://KugouAvaloniaPlayer/", f"avares://{PACKAGE_ID}/"),
                        ("Assets/ka-logo.png", "Assets/wellmusic-logo.png"),
                        ("Assets/ka-logo.webp", "Assets/wellmusic-logo.webp"),
                        ("Assets/ka-music.ico", "Assets/wellmusic.ico"),
                        ("ka-logo.png", "wellmusic-logo.png"),
                        ("ka-logo.webp", "wellmusic-logo.webp"),
                        ("ka-music.ico", "wellmusic.ico"),
                        ('Title="KA Music"', f'Title="{APP_DISPLAY_NAME}"'),
                        ('Name="KA Music"', f'Name="{APP_DISPLAY_NAME}"'),
                        ('Text="KA Music"', f'Text="{APP_DISPLAY_NAME}"'),
                        ("TargetNullValue='KA Music'", f"TargetNullValue='{APP_DISPLAY_NAME}'"),
                        ("· KA Music", f"· {APP_DISPLAY_NAME}"),
                        ('"KA Music"', f'"{APP_DISPLAY_NAME}"'),
                    ],
                ):
                    changed.append(str(f.relative_to(REPO_ROOT)))

    # 4. 界面、托盘、关于页、弹窗与窗口清单
    ui_rules: list[tuple[Path, list[tuple[str, str]], list[tuple[str, str]]]] = [
        (
            app_dir / "Views" / "MainWindow.axaml",
            [('Icon="/Assets/ka-music.ico"', 'Icon="/Assets/wellmusic.ico"'), ('Title="KA Music"', f'Title="{APP_DISPLAY_NAME}"')],
            [],
        ),
        (
            app_dir / "Controls" / "BottomPlaybackControl.axaml",
            [("TargetNullValue='KA Music'", f"TargetNullValue='{APP_DISPLAY_NAME}'")],
            [],
        ),
        (
            app_dir / "Controls" / "KugouWindow.cs",
            [("/// Application window chrome used by KA Music.", f"/// Application window chrome used by {APP_DISPLAY_NAME}.")],
            [],
        ),
        (
            app_dir / "App.TrayIcon.cs",
            [("Assets/ka-music.ico", "Assets/wellmusic.ico"), ('ToolTipText = "KA Music"', f'ToolTipText = "{APP_DISPLAY_NAME}"')],
            [],
        ),
        (
            app_dir / "Views" / "Settings" / "AboutSection.axaml",
            [
                ('Source="/Assets/ka-logo.webp"', 'Source="/Assets/wellmusic-logo.webp"'),
                ('<Border Classes="Pill" Margin="0,0,8,0">', '<Border Classes="Pill">'),
            ],
            [(r'\s*<TextBlock[^>]*Text="反馈群：1081635731"[^>]*/>\s*\n?', "\n")],
        ),
        (
            app_dir / "ViewModels" / "SettingViewModel.cs",
            [
                ('"https://github.com/Linsxyx/KugouMusic.NET"', f'"{REPO_URL}"'),
                ('AppDisplayName => "KA Music"', f'AppDisplayName => "{APP_DISPLAY_NAME}"'),
            ],
            [],
        ),
        (
            app_dir / "app.manifest",
            [('name="KugouAvaloniaPlayer.Desktop"', 'name="WELL.WellMusic.Desktop"')],
            [],
        ),
        (
            app_dir / "Services" / "TaskbarLyricsService.Windows.cs",
            [("KugouTaskbarLyrics.exe", TASKBAR_LYRICS_EXE)],
            [],
        ),
        (
            app_dir / "Services" / "DesktopLyric" / "WaylandDesktopLyricSession.cs",
            [("kugou-wayland-lyrics", WAYLAND_LYRICS_BIN)],
            [],
        ),
        (
            app_dir / "Services" / "Startup" / "StartupActivationPrimitives.cs",
            [
                ('"KugouAvaloniaPlayer.SingleInstance"', '"wellmusic.SingleInstance"'),
                ('"KugouAvaloniaPlayer.Activation"', '"wellmusic.Activation"'),
                ('"KugouAvaloniaPlayer-single-instance"', '"wellmusic-single-instance"'),
                ('"KugouAvaloniaPlayer-activation"', '"wellmusic-activation"'),
            ],
            [
                (r'(public const string MutexName\s*=\s*)"[^"]+";', r'\1"wellmusic-single-instance";'),
                (r'(public const string PipeName\s*=\s*)"[^"]+";', r'\1"wellmusic-activation";'),
            ],
        ),
        (
            app_dir / "Services" / "Startup" / "CrashReporting.cs",
            [
                ('"kg-.log"', f'"{PACKAGE_ID}-.log"'),
                ('"kg-crash-fallback.log"', f'"{PACKAGE_ID}-crash-fallback.log"'),
            ],
            [],
        ),
        (
            app_dir / "Services" / "AppDbContext.cs",
            [('"kugou-player.db"', f'"{PACKAGE_ID}.db"')],
            [],
        ),
        (
            app_dir / "Services" / "Jellyfin" / "JellyfinClient.cs",
            [('ProductInfoHeaderValue("KugouAvaloniaPlayer"', f'ProductInfoHeaderValue("{PACKAGE_ID}"')],
            [],
        ),
        (
            app_dir / "Services" / "SystemMediaSession" / "WindowsAppIdentity.cs",
            [
                ('AppUserModelId = "KugouAvaloniaPlayer"', 'AppUserModelId = "WELL.WellMusic"'),
                ('ShortcutFileName = "KugouAvaloniaPlayer.lnk"', f'ShortcutFileName = "{APP_DISPLAY_NAME}.lnk"'),
                ('DisplayName = "KA Music"', f'DisplayName = "{APP_DISPLAY_NAME}"'),
            ],
            [],
        ),
        (
            app_dir / "Services" / "SystemMediaSession" / "SystemMediaSessionService.Windows.cs",
            [('DefaultWindowTitle = "KA Music"', f'DefaultWindowTitle = "{APP_DISPLAY_NAME}"')],
            [],
        ),
        (
            app_dir / "Services" / "SystemMediaSession" / "SystemMediaSessionService.MacOS.cs",
            [('title = "KA Music"', f'title = "{APP_DISPLAY_NAME}"')],
            [],
        ),
        (
            app_dir / "Services" / "SystemMediaSession" / "SystemMediaSessionService.Linux.cs",
            [
                ('org.mpris.MediaPlayer2.kugou_avalonia', f'org.mpris.MediaPlayer2.{PACKAGE_ID}'),
                ('org.mpris.MediaPlayer2.KugouAvaloniaPlayer', f'org.mpris.MediaPlayer2.{PACKAGE_ID}'),
                ('VariantValue.String("KA Music")', f'VariantValue.String("{APP_DISPLAY_NAME}")'),
                ('VariantValue.String("KugouAvaloniaPlayer")', f'VariantValue.String("{PACKAGE_ID}")'),
                ('/com/kugou/KAMusic/Track/', '/com/wellmusic/WellMusic/Track/'),
            ],
            [],
        ),
    ]
    for path, reps, regs in ui_rules:
        if replace_in_file(path, reps, regs):
            changed.append(str(path.relative_to(REPO_ROOT)))

    # 5. AppData 数据与缓存目录及数据库名统一为 wellmusic
    appdata_files = [
        app_dir / "App.axaml.cs",
        app_dir / "ViewModels" / "SettingViewModel.cs",
        app_dir / "Services" / "AppDbContext.cs",
        app_dir / "Services" / "SettingsService.cs",
        app_dir / "Services" / "KugouSessionPersistence.cs",
        app_dir / "Services" / "LocalMusicLibraryService.cs",
        app_dir / "Services" / "PersistentLyricParseCache.cs",
        app_dir / "Services" / "FavoritePlaylistService.cs",
        app_dir / "Services" / "PlaybackHistoryService.cs",
        app_dir / "Services" / "Startup" / "CrashReporting.cs",
        app_dir / "Services" / "Startup" / "GraphicsBackendSelection.cs",
        app_dir / "Services" / "SystemMediaSession" / "SystemMediaSessionService.Windows.cs",
        app_dir / "Services" / "SystemMediaSession" / "SystemMediaSessionService.Linux.cs",
        REPO_ROOT / "src" / "Libraries" / "KaMusic.Core" / "Storage" / "CoreStorageContext.cs",
        REPO_ROOT / "src" / "Libraries" / "SimpleAudio" / "PersistentAudioAnalysisCache.cs",
        REPO_ROOT / "src" / "Libraries" / "SimpleAudio" / "RemoteAudioCache.cs",
    ]
    for path in appdata_files:
        if replace_in_file(path, [('"kugou"', f'"{PACKAGE_ID}"'), ('"kugou-player.db"', f'"{PACKAGE_ID}.db"')]):
            changed.append(str(path.relative_to(REPO_ROOT)))

    storage_test_files = [
        REPO_ROOT / "src" / "Tests" / "KaMusic.Tests" / "AppCoreStorageTests.cs",
        REPO_ROOT / "src" / "Tests" / "KaMusic.Cli.Tests" / "TerminalPlaybackNonBlockingTests.cs",
        REPO_ROOT / "src" / "Tests" / "KaMusic.Cli.Tests" / "TerminalListeningTrackMapperTests.cs",
    ]
    for path in storage_test_files:
        if replace_in_file(path, [('"kugou-player.db"', f'"{PACKAGE_ID}.db"')]):
            changed.append(str(path.relative_to(REPO_ROOT)))

    return changed


def configure_native_and_installer() -> list[str]:
    changed: list[str] = []

    cmake_file = REPO_ROOT / "src" / "Native" / "KugouTaskbarLyricsNative" / "CMakeLists.txt"
    if cmake_file.exists():
        txt = cmake_file.read_text(encoding="utf-8")
        if 'OUTPUT_NAME "wellmusic-taskbar-lyrics"' not in txt:
            txt = txt.rstrip() + '\nset_target_properties(KugouTaskbarLyricsNative PROPERTIES OUTPUT_NAME "wellmusic-taskbar-lyrics")\n'
            cmake_file.write_text(txt, encoding="utf-8", newline="\n")
            changed.append(str(cmake_file.relative_to(REPO_ROOT)))

    native_rules = [
        (
            REPO_ROOT / "src" / "Native" / "KugouTaskbarLyricsNative" / "src" / "plugin" / "Plugin.cppm",
            [("Taskbar-Lyrics-Musicfox", "Taskbar-Lyrics-WellMusic")],
        ),
        (
            REPO_ROOT / "src" / "Native" / "KugouTaskbarLyricsNative" / "src" / "window" / "Window.cppm",
            [("taskbar_lyrics_musicfox", "taskbar_lyrics_wellmusic")],
        ),
        (
            REPO_ROOT / "src" / "Native" / "KugouTaskbarLyricsNative" / "src" / "window" / "WindowWin10.cppm",
            [("taskbar_lyrics_musicfox_win10", "taskbar_lyrics_wellmusic_win10")],
        ),
        (
            REPO_ROOT / "src" / "Native" / "KugouWaylandLyrics" / "Cargo.toml",
            [('name = "kugou-wayland-lyrics"', f'name = "{WAYLAND_LYRICS_BIN}"')],
        ),
        (
            REPO_ROOT / "src" / "Native" / "KugouWaylandLyrics" / "build.sh",
            [("kugou-wayland-lyrics", WAYLAND_LYRICS_BIN), ("KugouAvaloniaPlayer", PACKAGE_ID)],
        ),
        (
            REPO_ROOT / "src" / "Native" / "KugouWaylandLyrics" / "src" / "window.rs",
            [("kugou-wayland-lyrics", WAYLAND_LYRICS_BIN)],
        ),
        (
            REPO_ROOT / "src" / "Native" / "KugouWaylandLyrics" / "README.md",
            [("kugou-wayland-lyrics", WAYLAND_LYRICS_BIN), ("KugouAvaloniaPlayer", PACKAGE_ID)],
        ),
        (
            REPO_ROOT / ".github" / "scripts" / "customize-velopack-msi.ps1",
            [
                ("$AppFolderName = 'KugouAvaloniaPlayer'", f"$AppFolderName = '{PACKAGE_ID}'"),
                ("SetKugouAvaloniaPlayerInstallFolder", "SetWellMusicInstallFolder"),
                ("KugouAvaloniaPlayer", PACKAGE_ID),
            ],
        ),
    ]
    for path, reps in native_rules:
        if replace_in_file(path, reps):
            changed.append(str(path.relative_to(REPO_ROOT)))

    return changed


def configure_cli(target_version: str) -> list[str]:
    changed: list[str] = []
    cli_dir = REPO_ROOT / "src" / "Apps" / "KaMusic.Cli"

    csproj = cli_dir / "KaMusic.Cli.csproj"
    if csproj.exists():
        txt = csproj.read_text(encoding="utf-8")
        new_txt = txt
        if "<AssemblyName>" not in new_txt:
            new_txt = new_txt.replace(
                "<OutputType>Exe</OutputType>",
                f"<OutputType>Exe</OutputType>\n        <AssemblyName>{CLI_BIN_NAME}</AssemblyName>\n        <RootNamespace>KaMusic.Cli</RootNamespace>\n        <Product>{APP_DISPLAY_NAME} CLI</Product>\n        <Version>{target_version}</Version>",
            )
        else:
            new_txt = re.sub(r"<AssemblyName>[^<]+</AssemblyName>", f"<AssemblyName>{CLI_BIN_NAME}</AssemblyName>", new_txt)
            new_txt = re.sub(r"<Version>[^<]+</Version>", f"<Version>{target_version}</Version>", new_txt)
        if new_txt != txt:
            csproj.write_text(new_txt, encoding="utf-8", newline="\n")
            changed.append(str(csproj.relative_to(REPO_ROOT)))

    program_cs = f"""using System.Diagnostics;
using System.Text;
using KaMusic.Cli.Services;
using KaMusic.Cli.Tui;
using SimpleAudio;

namespace KaMusic.Cli;

internal static class Program
{{
    private static async Task<int> Main(string[] args)
    {{
        TerminalRenderer.EnableWindowsVirtualTerminalStatic();
        Console.OutputEncoding = Encoding.UTF8;
        Console.InputEncoding = Encoding.UTF8;

        if (args.Length > 0 &&
            (args.Contains("--self-test", StringComparer.OrdinalIgnoreCase) ||
             args.Contains("--preview-image", StringComparer.OrdinalIgnoreCase)))
        {{
            return await CliDiagnostics.RunAsync(args);
        }}

        var updateRequested = false;
        SimpleAudioPlayer.Initialize();
        try
        {{
            await using var app = new TerminalApp();
            await app.RunAsync();
            updateRequested = app.UpdateRequested;
        }}
        finally
        {{
            SimpleAudioPlayer.Free();
        }}

        if (!updateRequested)
        {{
            return 0;
        }}

        ShowReleaseUpdatePrompt();
        return 0;
    }}

    private static void ShowReleaseUpdatePrompt()
    {{
        const string releaseUrl = "{REPO_URL}/releases";
        Console.WriteLine("[{PACKAGE_ID}] 请前往发布页下载最新客户端：{REPO_URL}/releases");
        try
        {{
            Process.Start(new ProcessStartInfo {{ FileName = releaseUrl, UseShellExecute = true }});
        }}
        catch
        {{
            // 忽略无图形环境打开浏览器失败
        }}
    }}
}}
"""
    if write_if_changed(cli_dir / "Program.cs", program_cs):
        changed.append("src/Apps/KaMusic.Cli/Program.cs")

    update_svc = f"""using System.Reflection;
using System.Text.Json;

namespace KaMusic.Cli.Services;

internal enum CliInstallSource
{{
    Standalone,
    NpmWrapper,
    NpmDirect
}}

// 检测 GitHub Releases 最新版本（内置国内加速镜像自动切换），并提供版本比对与状态文案。
internal sealed class TerminalUpdateService
{{
    public const int UpdateExitCode = 42;
    public const string ReleasesUrl = "{REPO_URL}/releases";

    private static readonly string[] CheckUrls =
    [
        "https://gh-proxy.com/{REPO_URL}/releases/latest/download/release-notes.json",
        "https://ghfast.top/{REPO_URL}/releases/latest/download/release-notes.json",
        "https://v6.gh-proxy.com/{REPO_URL}/releases/latest/download/release-notes.json",
        "https://ghproxy.net/{REPO_URL}/releases/latest/download/release-notes.json",
        "https://wget.la/{REPO_URL}/releases/latest/download/release-notes.json",
        "https://api.github.com/repos/{REPO_SLUG}/releases/latest"
    ];

    private static readonly HttpClient SharedHttp = CreateHttpClient();

    public TerminalUpdateService()
    {{
        CurrentVersion = ResolveCurrentVersion();
    }}

    public string CurrentVersion {{ get; }}
    public string? LatestVersion {{ get; private set; }}
    public bool HasUpdate {{ get; private set; }}
    public bool IsChecking {{ get; private set; }}
    public bool SupportsInPlaceNpmUpdate => false;

    public string DisplayValue =>
        IsChecking
            ? $"v{{CurrentVersion}} (正在检查...)"
            : HasUpdate && !string.IsNullOrEmpty(LatestVersion)
                ? $"v{{CurrentVersion}} -> v{{LatestVersion}} 可更新"
                : !string.IsNullOrEmpty(LatestVersion)
                    ? $"v{{CurrentVersion}} (已是最新)"
                    : $"v{{CurrentVersion}}";

    public string HintText =>
        HasUpdate && !string.IsNullOrEmpty(LatestVersion)
            ? $"按 Enter 或快捷键 U 打开 v{{LatestVersion}} 发布页面"
            : "按 Enter 或快捷键 U 检查最新发行版本";

    private static HttpClient CreateHttpClient()
    {{
        var client = new HttpClient
        {{
            Timeout = TimeSpan.FromSeconds(6)
        }};
        client.DefaultRequestHeaders.UserAgent.ParseAdd("WELL-MUSIC-CLI/1.0");
        return client;
    }}

    public static CliInstallSource DetectInstallSource(string? npmWrapperEnv = null, string? processPath = null)
    {{
        if (string.Equals(npmWrapperEnv, "1", StringComparison.Ordinal))
        {{
            return CliInstallSource.NpmWrapper;
        }}

        var path = processPath ?? Environment.ProcessPath ?? string.Empty;
        if (path.Contains("node_modules", StringComparison.OrdinalIgnoreCase))
        {{
            return CliInstallSource.NpmDirect;
        }}

        return CliInstallSource.Standalone;
    }}

    public async Task<(bool HasUpdate, string Message)> CheckForUpdateAsync(CancellationToken ct = default)
    {{
        if (IsChecking)
        {{
            return (HasUpdate, "正在检查更新...");
        }}

        IsChecking = true;
        try
        {{
            foreach (var url in CheckUrls)
            {{
                try
                {{
                    using var resp = await SharedHttp.GetAsync(url, ct);
                    if (!resp.IsSuccessStatusCode)
                    {{
                        continue;
                    }}

                    await using var stream = await resp.Content.ReadAsStreamAsync(ct);
                    using var doc = await JsonDocument.ParseAsync(stream, cancellationToken: ct);
                    var rawTag = ExtractLatestTag(doc.RootElement);
                    if (string.IsNullOrWhiteSpace(rawTag))
                    {{
                        continue;
                    }}

                    var latest = NormalizeVersion(rawTag);
                    LatestVersion = latest;
                    HasUpdate = CompareSemVer(latest, CurrentVersion) > 0;
                    return HasUpdate
                        ? (true, $"发现新版本 v{{latest}}（当前 v{{CurrentVersion}}），按 U 获取更新")
                        : (false, $"当前已是最新版本 v{{CurrentVersion}}");
                }}
                catch
                {{
                    // 超时或异常自动切换下一加速节点
                }}
            }}

            return (false, "检查更新失败：暂时无法连接更新通道");
        }}
        finally
        {{
            IsChecking = false;
        }}
    }}

    private static string? ExtractLatestTag(JsonElement root)
    {{
        if (root.ValueKind == JsonValueKind.Array && root.GetArrayLength() > 0)
        {{
            var first = root[0];
            if (first.TryGetProperty("tag_name", out var tagProp))
                return tagProp.GetString();
        }}
        else if (root.ValueKind == JsonValueKind.Object && root.TryGetProperty("tag_name", out var tagProp))
        {{
            return tagProp.GetString();
        }}

        return null;
    }}

    private static string ResolveCurrentVersion()
    {{
        var envVer = Environment.GetEnvironmentVariable("WELLMUSIC_VERSION")?.Trim();
        if (!string.IsNullOrWhiteSpace(envVer))
        {{
            return NormalizeVersion(envVer);
        }}

        var infoVer = typeof(TerminalUpdateService).Assembly
            .GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion;
        if (!string.IsNullOrWhiteSpace(infoVer))
        {{
            return NormalizeVersion(infoVer);
        }}

        var asmVer = typeof(TerminalUpdateService).Assembly.GetName().Version;
        return asmVer != null ? $"{{asmVer.Major}}.{{asmVer.Minor}}.{{Math.Max(0, asmVer.Build)}}" : "{target_version}";
    }}

    private static string NormalizeVersion(string raw)
    {{
        var clean = raw.TrimStart('v', 'V');
        var plusIdx = clean.IndexOf('+');
        if (plusIdx > 0)
        {{
            clean = clean[..plusIdx];
        }}

        return clean;
    }}

    internal static int CompareSemVer(string a, string b)
    {{
        var (coreA, preA) = SplitSemVer(a);
        var (coreB, preB) = SplitSemVer(b);

        var len = Math.Max(coreA.Length, coreB.Length);
        for (var i = 0; i < len; i++)
        {{
            var va = i < coreA.Length && int.TryParse(coreA[i], out var na) ? na : 0;
            var vb = i < coreB.Length && int.TryParse(coreB[i], out var nb) ? nb : 0;
            if (va != vb)
            {{
                return va.CompareTo(vb);
            }}
        }}

        if (preA.Length == 0 && preB.Length == 0)
        {{
            return 0;
        }}

        if (preA.Length == 0)
        {{
            return 1;
        }}

        if (preB.Length == 0)
        {{
            return -1;
        }}

        var preLen = Math.Max(preA.Length, preB.Length);
        for (var i = 0; i < preLen; i++)
        {{
            if (i >= preA.Length)
            {{
                return -1;
            }}

            if (i >= preB.Length)
            {{
                return 1;
            }}

            var idA = preA[i];
            var idB = preB[i];
            var numA = int.TryParse(idA, out var parsedA);
            var numB = int.TryParse(idB, out var parsedB);
            if (numA && numB)
            {{
                if (parsedA != parsedB)
                {{
                    return parsedA.CompareTo(parsedB);
                }}
            }}
            else if (numA != numB)
            {{
                return numA ? -1 : 1;
            }}
            else
            {{
                var cmp = string.CompareOrdinal(idA, idB);
                if (cmp != 0)
                {{
                    return cmp;
                }}
            }}
        }}

        return 0;
    }}

    private static (string[] Core, string[] PreRelease) SplitSemVer(string raw)
    {{
        var normalized = NormalizeVersion(raw);
        var dashIdx = normalized.IndexOf('-');
        if (dashIdx < 0)
        {{
            return (normalized.Split('.'), []);
        }}

        return (normalized[..dashIdx].Split('.'), normalized[(dashIdx + 1)..].Split('.'));
    }}
}}
"""
    if write_if_changed(cli_dir / "Services" / "TerminalUpdateService.cs", update_svc):
        changed.append("src/Apps/KaMusic.Cli/Services/TerminalUpdateService.cs")

    cli_replacements: list[tuple[Path, list[tuple[str, str]]]] = [
        (cli_dir / "TerminalApp.cs", [("正在检查 npm (@linsxyx/kamusic) 最新版本...", "正在通过国内加速通道检查 WELL MUSIC 最新版本...")]),
        (
            cli_dir / "Views" / "WorkspaceViews.cs",
            [
                ('("♪ KA Music ", theme.AccentBold)', f'("♪ {CLI_DISPLAY_NAME} ", theme.AccentBold)'),
                ("确定要退出 Kugou TUI 播放器吗？", f"确定要退出 {CLI_DISPLAY_NAME} 终端播放器吗？"),
            ],
        ),
        (
            cli_dir / "CliDiagnostics.cs",
            [
                ('Singer = "Kugou TUI"', f'Singer = "{CLI_DISPLAY_NAME} CLI"'),
                ("kamusic-local-selftest-", f"{PACKAGE_ID}-local-selftest-"),
                ('"kugou-player.db"', f'"{PACKAGE_ID}.db"'),
            ],
        ),
        (cli_dir / "Services" / "TerminalSettingsStore.cs", [('"kugou"', f'"{PACKAGE_ID}"')]),
        (cli_dir / "Services" / "TerminalSessionPersistence.cs", [('"kugou"', f'"{PACKAGE_ID}"'), ("ApplicationData/kugou/", f"ApplicationData/{PACKAGE_ID}/")]),
        (cli_dir / "Services" / "TerminalLocalMusicService.cs", [('"kugou"', f'"{PACKAGE_ID}"'), ('kugou-player.db', f'{PACKAGE_ID}.db')]),
    ]
    for path, reps in cli_replacements:
        if replace_in_file(path, reps):
            changed.append(str(path.relative_to(REPO_ROOT)))

    cli_readme = f"""# {APP_DISPLAY_NAME} CLI 终端播放器

{APP_DISPLAY_NAME} CLI 是轻量级全平台终端 TUI 音乐播放器，内置差量渲染与多协议终端图片引擎，支持 KRC 逐字歌词、实时音频频谱可视化与多端登录态共享。

## 获取与运行

前往 [GitHub Releases]({REPO_URL}/releases) 下载对应平台发行包，或使用 .NET SDK 从源码运行：

```bash
dotnet run --project src/Apps/KaMusic.Cli/KaMusic.Cli.csproj
```

自检诊断：

```bash
dotnet run --project src/Apps/KaMusic.Cli/KaMusic.Cli.csproj -- --self-test
```
"""
    if write_if_changed(cli_dir / "README.md", cli_readme):
        changed.append("src/Apps/KaMusic.Cli/README.md")

    npm_script = REPO_ROOT / ".github" / "scripts" / "publish-cli-npm.mjs"
    if npm_script.exists():
        npm_script.unlink()
        changed.append("removed:.github/scripts/publish-cli-npm.mjs")

    return changed


def patch_audio_device_gate() -> list[str]:
    changed: list[str] = []
    simple_audio_dir = REPO_ROOT / "src" / "Libraries" / "SimpleAudio"

    state_cs = simple_audio_dir / "SimpleAudioPlayer.State.cs"
    if replace_in_file(
        state_cs,
        [
            (
                "    private sealed class PlayerRuntimeState\n    {\n        public readonly object EffectsGate = new();",
                "    private sealed class PlayerRuntimeState\n    {\n        public readonly object StateGate = new();\n        public readonly object EffectsGate = new();",
            ),
            (
                "        public readonly Lock StateGate = new();",
                "        public readonly object StateGate = new();",
            ),
        ],
    ):
        changed.append(str(state_cs.relative_to(REPO_ROOT)))

    player_cs = simple_audio_dir / "SimpleAudioPlayer.cs"
    if replace_in_file(
        player_cs,
        [
            (
                "    private static readonly Lock BassDeviceGate = new();",
                """    private const int BassDeviceGateTimeoutMs = 5000;
    private const int BassDeviceGatePollSliceMs = 200;

    private sealed class BassDeviceGateBox
    {
        public Thread? Owner;
        public int RecursionCount;
    }

    private static BassDeviceGateBox _bassDeviceGate = new();

    private static bool TryEnterBassDeviceGate(int timeoutMs, out BassDeviceGateBox? enteredGate)
    {
        var deadline = timeoutMs == Timeout.Infinite
            ? long.MaxValue
            : Environment.TickCount64 + Math.Max(0, timeoutMs);

        while (true)
        {
            var box = Volatile.Read(ref _bassDeviceGate);
            var remainingMs = timeoutMs == Timeout.Infinite
                ? BassDeviceGatePollSliceMs
                : (int)Math.Max(0, deadline - Environment.TickCount64);
            var sliceMs = Math.Min(BassDeviceGatePollSliceMs, remainingMs);

            if (Monitor.TryEnter(box, sliceMs))
            {
                if (!ReferenceEquals(box, Volatile.Read(ref _bassDeviceGate)))
                {
                    Monitor.Exit(box);
                    continue;
                }

                if (box.RecursionCount++ == 0)
                {
                    Volatile.Write(ref box.Owner, Thread.CurrentThread);
                }

                enteredGate = box;
                return true;
            }

            var owner = Volatile.Read(ref box.Owner);
            if (owner is { IsAlive: false })
            {
                Interlocked.CompareExchange(ref _bassDeviceGate, new BassDeviceGateBox(), box);
                Console.WriteLine("[BASS Gate Warning] 检测到持有设备锁的线程已退出，自动恢复设备锁。");
                continue;
            }

            if (Environment.TickCount64 >= deadline)
            {
                enteredGate = null;
                return false;
            }
        }
    }

    private static void ExitBassDeviceGate(BassDeviceGateBox? enteredGate)
    {
        if (enteredGate == null)
        {
            return;
        }

        if (--enteredGate.RecursionCount <= 0)
        {
            enteredGate.RecursionCount = 0;
            Volatile.Write(ref enteredGate.Owner, null);
        }

        Monitor.Exit(enteredGate);
    }""",
            ),
            (
                """    public static void Initialize(int preferredDeviceId = Bass.DefaultDevice)
    {
        lock (BassDeviceGate)
        {""",
                """    public static void Initialize(int preferredDeviceId = Bass.DefaultDevice)
    {
        if (!TryEnterBassDeviceGate(BassDeviceGateTimeoutMs, out var gate))
            return;

        try
        {
            InitializeLocked(preferredDeviceId);
        }
        finally
        {
            ExitBassDeviceGate(gate);
        }
    }

    private static void InitializeLocked(int preferredDeviceId)
    {""",
            ),
            (
                "            Bass.Configure(Configuration.NetReadTimeOut, NetworkReadTimeoutMilliseconds);\n        }",
                "        Bass.Configure(Configuration.NetReadTimeOut, NetworkReadTimeoutMilliseconds);",
            ),
            (
                """    public static IReadOnlyList<AudioOutputDevice> GetOutputDevices()
    {
        if (UsesSystemAudioRoute)
            return [AudioOutputDevice.SystemDefault];

        lock (BassDeviceGate)
        {""",
                """    public static IReadOnlyList<AudioOutputDevice> GetOutputDevices()
    {
        if (UsesSystemAudioRoute)
            return [AudioOutputDevice.SystemDefault];

        if (!TryEnterBassDeviceGate(BassDeviceGateTimeoutMs, out var gate))
            return [AudioOutputDevice.SystemDefault];

        try
        {
            return GetOutputDevicesLocked();
        }
        finally
        {
            ExitBassDeviceGate(gate);
        }
    }

    private static IReadOnlyList<AudioOutputDevice> GetOutputDevicesLocked()
    {""",
            ),
            (
                "            return devices;\n        }",
                "        return devices;",
            ),
            (
                """        if (UsesSystemAudioRoute)
            return false;

        lock (BassDeviceGate)
        {""",
                """        if (UsesSystemAudioRoute)
            return false;

        if (!TryEnterBassDeviceGate(BassDeviceGateTimeoutMs, out var gate))
            return false;

        try
        {
            return IsOutputDeviceAvailableLocked(deviceId);
        }
        finally
        {
            ExitBassDeviceGate(gate);
        }
    }

    private static bool IsOutputDeviceAvailableLocked(int deviceId)
    {""",
            ),
            (
                "                   !IsBassDefaultDeviceEntry(deviceId, info);\n        }",
                "               !IsBassDefaultDeviceEntry(deviceId, info);",
            ),
            (
                """    public static int GetCurrentOutputDeviceSpeakerCount()
    {
        lock (BassDeviceGate)
        {""",
                """    public static int GetCurrentOutputDeviceSpeakerCount()
    {
        if (!TryEnterBassDeviceGate(BassDeviceGateTimeoutMs, out var gate))
            return 2;

        try
        {
            return GetCurrentOutputDeviceSpeakerCountLocked();
        }
        finally
        {
            ExitBassDeviceGate(gate);
        }
    }

    private static int GetCurrentOutputDeviceSpeakerCountLocked()
    {""",
            ),
            (
                "            return 2;\n        }\n    }",
                "        return 2;\n    }",
            ),
        ],
    ):
        changed.append(str(player_cs.relative_to(REPO_ROOT)))

    asio_cs = simple_audio_dir / "SimpleAudioPlayer.Asio.cs"
    if replace_in_file(
        asio_cs,
        [
            (
                """    public static string? ActiveAsioDeviceKey
    {
        get
        {
            if (!IsAsioSupported)
                return null;

            lock (BassDeviceGate)
                return _selectedAsioOutput?.Device.Key;
        }
    }

    public static IReadOnlyList<AsioOutputDevice> GetAsioOutputDevices(out string? error)
    {
        if (!IsAsioSupported)
        {
            error = "ASIO 输出需要 Windows x64 版播放器。";
            return [];
        }

        lock (BassDeviceGate)
            return AsioOutput.GetDevices(out error);
    }""",
                """    public static string? ActiveAsioDeviceKey
    {
        get
        {
            if (!IsAsioSupported || !TryEnterBassDeviceGate(1000, out var gate))
                return null;

            try
            {
                return _selectedAsioOutput?.Device.Key;
            }
            finally
            {
                ExitBassDeviceGate(gate);
            }
        }
    }

    public static IReadOnlyList<AsioOutputDevice> GetAsioOutputDevices(out string? error)
    {
        if (!IsAsioSupported)
        {
            error = "ASIO 输出需要 Windows x64 版播放器。";
            return [];
        }

        if (!TryEnterBassDeviceGate(BassDeviceGateTimeoutMs, out var gate))
        {
            error = "音频设备初始化忙，请稍后重试。";
            return [];
        }

        try
        {
            return AsioOutput.GetDevices(out error);
        }
        finally
        {
            ExitBassDeviceGate(gate);
        }
    }""",
            ),
            (
                """    [SupportedOSPlatform("windows")]
    private static bool SetAsioOutputDeviceWindows(string? deviceKey, out string? error)
    {
        lock (BassDeviceGate)
        {""",
                """    [SupportedOSPlatform("windows")]
    private static bool SetAsioOutputDeviceWindows(string? deviceKey, out string? error)
    {
        if (!TryEnterBassDeviceGate(BassDeviceGateTimeoutMs, out var gate))
        {
            error = "音频设备操作超时，请稍后重试。";
            return false;
        }

        try
        {
            return SetAsioOutputDeviceWindowsLocked(deviceKey, out error);
        }
        finally
        {
            ExitBassDeviceGate(gate);
        }
    }

    [SupportedOSPlatform("windows")]
    private static bool SetAsioOutputDeviceWindowsLocked(string? deviceKey, out string? error)
    {""",
            ),
            (
                """            // The old device keeps rendering until the existing decks release their sources.
            _selectedAsioOutput = output;
            if (previous != null)
                ReleaseUnusedAsioOutput(previous);

            return true;
        }
    }""",
                """        // The old device keeps rendering until the existing decks release their sources.
        _selectedAsioOutput = output;
        if (previous != null)
            ReleaseUnusedAsioOutput(previous);

        return true;
    }""",
            ),
            (
                """    [SupportedOSPlatform("windows")]
    private static bool OpenAsioControlPanelWindows(out string? error)
    {
        AsioOutput output;
        lock (BassDeviceGate)
        {
            if (_selectedAsioOutput == null)
            {
                error = "请先启用 ASIO 输出。";
                return false;
            }

            output = _selectedAsioOutput;
            if (output.IsControlPanelOpen)
            {
                error = "ASIO 驱动控制面板已打开。";
                return false;
            }

            output.IsControlPanelOpen = true;
        }

        try
        {
            return output.OpenControlPanel(out error);
        }
        finally
        {
            lock (BassDeviceGate)
            {
                output.IsControlPanelOpen = false;
                ReleaseUnusedAsioOutput(output);
            }
        }
    }""",
                """    [SupportedOSPlatform("windows")]
    private static bool OpenAsioControlPanelWindows(out string? error)
    {
        AsioOutput output;
        if (!TryEnterBassDeviceGate(BassDeviceGateTimeoutMs, out var enterGate))
        {
            error = "音频设备操作超时，请稍后重试。";
            return false;
        }

        try
        {
            if (_selectedAsioOutput == null)
            {
                error = "请先启用 ASIO 输出。";
                return false;
            }

            output = _selectedAsioOutput;
            if (output.IsControlPanelOpen)
            {
                error = "ASIO 驱动控制面板已打开。";
                return false;
            }

            output.IsControlPanelOpen = true;
        }
        finally
        {
            ExitBassDeviceGate(enterGate);
        }

        try
        {
            return output.OpenControlPanel(out error);
        }
        finally
        {
            if (TryEnterBassDeviceGate(BassDeviceGateTimeoutMs, out var exitGate))
            {
                try
                {
                    output.IsControlPanelOpen = false;
                    ReleaseUnusedAsioOutput(output);
                }
                finally
                {
                    ExitBassDeviceGate(exitGate);
                }
            }
            else
            {
                output.IsControlPanelOpen = false;
            }
        }
    }""",
            ),
        ],
    ):
        changed.append(str(asio_cs.relative_to(REPO_ROOT)))

    transport_cs = simple_audio_dir / "SimpleAudioPlayer.Transport.cs"
    if replace_in_file(
        transport_cs,
        [
            (
                """        var flags = BassFlags.Default | BassFlags.Float;
        var sourceFlags = flags | BassFlags.Decode;
        int deviceSpeakers;
        int generation;
        lock (BassDeviceGate)
        {
            var selectedAsio = IsAsioSupported ? _selectedAsioOutput : null;
            if (selectedAsio != null)
                sourceFlags |= BassFlags.AsyncFile;

            if (!TryInitializeStreamDevice(selectedAsio))
            {
                LastErrorDetail = $"音频输出设备初始化失败，preferredDevice={_preferredOutputDeviceId}";
                return false;
            }

            deviceSpeakers = GetCurrentOutputDeviceSpeakerCount();
            generation = Interlocked.Increment(ref _state.LoadGeneration);
            _state.PendingAbortableSource = pendingAbortable;
        }

        string? openError = null;
        var createdStream = 0;
        var abortedByNewerOperation = false;
        try
        {
            using var opened = openSourceStream(sourceFlags, deviceSpeakers);
            openError = opened.Error;

            lock (BassDeviceGate)
            {
                if (ReferenceEquals(_state.PendingAbortableSource, pendingAbortable))
                {
                    _state.PendingAbortableSource = null;
                }

                if (Volatile.Read(ref _state.LoadGeneration) != generation)
                {
                    abortedByNewerOperation = true;
                }
                else if (opened.IsSuccess)
                {
                    var asioOutput = OperatingSystem.IsWindows() && IsAsioSupported ? _selectedAsioOutput : null;
                    var tempoFlags = flags | BassFlags.FxFreeSource;
                    if (asioOutput != null)
                        tempoFlags |= BassFlags.Decode;

                    var tempoStream = TryInitializeStreamDevice(asioOutput)
                        ? BassFx.TempoCreate(opened.Handle, tempoFlags)
                        : 0;
                    if (tempoStream == 0)
                    {
                        openError = $"BASS_FX TempoCreate 失败(ch={opened.OutputChannels}): {Bass.LastError}";
                    }
                    else
                    {
                        var (sourceStream, owner) = opened.Detach();
                        var playback = new StreamPlayback(tempoStream, generation, remoteStatus, asioOutput);
                        Stream = tempoStream;
                        _state.Playback = playback;
                        SourceStream = sourceStream;
                        StreamSourceOwner = owner;

                        var asioAttachFailed = false;
                        if (asioOutput != null && OperatingSystem.IsWindows())
                        {
                            SyncProcedure endSync = EndSync;
                            EndSyncProc = endSync;
                            if (!asioOutput.AddSource(tempoStream, endSync, generation))
                            {
                                openError = $"ASIO 混音流添加音轨失败: {Bass.LastError}";
                                Stream = 0;
                                _state.Playback = null;
                                SourceStream = 0;
                                StreamSourceOwner = null;
                                EndSyncProc = null;
                                Bass.StreamFree(tempoStream);
                                owner?.Dispose();
                                asioAttachFailed = true;
                            }
                        }

                        if (!asioAttachFailed)
                        {
                            _state.SourceChannelLayout = opened.SourceLayout;
                            _state.OutputChannelLayout = opened.TargetLayout;
                            _state.SourceChannelCount = opened.SourceChannels;
                            _state.OutputChannelCount = opened.OutputChannels;
                            _state.SourceChannelLayoutName = opened.SourceLayoutName;
                            _state.OutputChannelLayoutName = opened.OutputLayoutName;
                            _state.ReloadableSourcePath = reloadableSourcePath;
                            createdStream = tempoStream;
                        }
                    }
                }
            }
        }
        finally
        {
            if (pendingAbortable != null)
            {
                lock (BassDeviceGate)
                {
                    if (ReferenceEquals(_state.PendingAbortableSource, pendingAbortable))
                    {
                        _state.PendingAbortableSource = null;
                    }
                }
            }
        }""",
                """        var flags = BassFlags.Default | BassFlags.Float;
        var sourceFlags = flags | BassFlags.Decode;
        int deviceSpeakers;
        int generation;
        if (!TryEnterBassDeviceGate(BassDeviceGateTimeoutMs, out var preGate))
        {
            LastErrorDetail = $"音频输出设备锁等待超时，preferredDevice={_preferredOutputDeviceId}";
            return false;
        }

        try
        {
            var selectedAsio = IsAsioSupported ? _selectedAsioOutput : null;
            if (selectedAsio != null)
                sourceFlags |= BassFlags.AsyncFile;

            if (!TryInitializeStreamDevice(selectedAsio))
            {
                LastErrorDetail = $"音频输出设备初始化失败，preferredDevice={_preferredOutputDeviceId}";
                return false;
            }

            deviceSpeakers = GetCurrentOutputDeviceSpeakerCount();
            lock (_state.StateGate)
            {
                generation = Interlocked.Increment(ref _state.LoadGeneration);
                _state.PendingAbortableSource = pendingAbortable;
            }
        }
        finally
        {
            ExitBassDeviceGate(preGate);
        }

        string? openError = null;
        var createdStream = 0;
        var abortedByNewerOperation = false;
        try
        {
            using var opened = openSourceStream(sourceFlags, deviceSpeakers);
            openError = opened.Error;

            bool staleBeforeCommit;
            lock (_state.StateGate)
            {
                if (ReferenceEquals(_state.PendingAbortableSource, pendingAbortable))
                {
                    _state.PendingAbortableSource = null;
                }

                staleBeforeCommit = Volatile.Read(ref _state.LoadGeneration) != generation;
            }

            if (staleBeforeCommit)
            {
                abortedByNewerOperation = true;
            }
            else if (opened.IsSuccess)
            {
                if (!TryEnterBassDeviceGate(BassDeviceGateTimeoutMs, out var commitGate))
                {
                    openError = "音频输出设备锁等待超时";
                }
                else
                {
                    var cleanupOrphanStream = 0;
                    IDisposable? cleanupOrphanOwner = null;
                    try
                    {
                        var asioOutput = OperatingSystem.IsWindows() && IsAsioSupported ? _selectedAsioOutput : null;
                        var tempoFlags = flags | BassFlags.FxFreeSource;
                        if (asioOutput != null)
                            tempoFlags |= BassFlags.Decode;

                        var tempoStream = TryInitializeStreamDevice(asioOutput)
                            ? BassFx.TempoCreate(opened.Handle, tempoFlags)
                            : 0;
                        if (tempoStream == 0)
                        {
                            openError = $"BASS_FX TempoCreate 失败(ch={opened.OutputChannels}): {Bass.LastError}";
                        }
                        else
                        {
                            lock (_state.StateGate)
                            {
                                if (Volatile.Read(ref _state.LoadGeneration) != generation)
                                {
                                    abortedByNewerOperation = true;
                                    cleanupOrphanStream = tempoStream;
                                    (_, cleanupOrphanOwner) = opened.Detach();
                                }
                                else
                                {
                                    var (sourceStream, owner) = opened.Detach();
                                    var playback = new StreamPlayback(tempoStream, generation, remoteStatus, asioOutput);
                                    Stream = tempoStream;
                                    _state.Playback = playback;
                                    SourceStream = sourceStream;
                                    StreamSourceOwner = owner;

                                    var asioAttachFailed = false;
                                    if (asioOutput != null && OperatingSystem.IsWindows())
                                    {
                                        SyncProcedure endSync = EndSync;
                                        EndSyncProc = endSync;
                                        if (!asioOutput.AddSource(tempoStream, endSync, generation))
                                        {
                                            openError = $"ASIO 混音流添加音轨失败: {Bass.LastError}";
                                            Stream = 0;
                                            _state.Playback = null;
                                            SourceStream = 0;
                                            StreamSourceOwner = null;
                                            EndSyncProc = null;
                                            cleanupOrphanStream = tempoStream;
                                            cleanupOrphanOwner = owner;
                                            asioAttachFailed = true;
                                        }
                                    }

                                    if (!asioAttachFailed)
                                    {
                                        _state.SourceChannelLayout = opened.SourceLayout;
                                        _state.OutputChannelLayout = opened.TargetLayout;
                                        _state.SourceChannelCount = opened.SourceChannels;
                                        _state.OutputChannelCount = opened.OutputChannels;
                                        _state.SourceChannelLayoutName = opened.SourceLayoutName;
                                        _state.OutputChannelLayoutName = opened.OutputLayoutName;
                                        _state.ReloadableSourcePath = reloadableSourcePath;
                                        createdStream = tempoStream;
                                    }
                                }
                            }
                        }
                    }
                    finally
                    {
                        ExitBassDeviceGate(commitGate);
                    }

                    if (cleanupOrphanStream != 0)
                    {
                        Bass.StreamFree(cleanupOrphanStream);
                    }

                    cleanupOrphanOwner?.Dispose();
                }
            }
        }
        finally
        {
            ClearPendingAbortableSource(pendingAbortable);
        }""",
            ),
            (
                """    // 打开并挂载音频流：设备初始化与句柄提交在短锁内完成，耗时探测/网络 I/O 在锁外执行，避免阻塞其他播放器实例与主线程 Stop。
    private bool LoadCore(""",
                """    private void ClearPendingAbortableSource(IAbortableStreamSource? pendingAbortable)
    {
        if (pendingAbortable == null)
        {
            return;
        }

        lock (_state.StateGate)
        {
            if (ReferenceEquals(_state.PendingAbortableSource, pendingAbortable))
            {
                _state.PendingAbortableSource = null;
            }
        }
    }

    // 打开并挂载音频流：设备初始化与句柄提交在短锁内完成，耗时探测/网络 I/O 在锁外执行，避免阻塞其他播放器实例与主线程 Stop。
    private bool LoadCore(""",
            ),
            (
                """    private void ClearPendingAbortableSource(IAbortableStreamSource? pendingAbortable)
    {
        if (pendingAbortable == null)
        {
            return;
        }

        lock (_state.StateGate)
        {
            if (ReferenceEquals(_state.PendingAbortableSource, pendingAbortable))
            {
                _state.PendingAbortableSource = null;
            }
        }
    }

    private void ClearPendingAbortableSource(IAbortableStreamSource? pendingAbortable)""",
                """    private void ClearPendingAbortableSource(IAbortableStreamSource? pendingAbortable)""",
            ),
            (
                """        finally
        {
            if (pendingAbortable != null)
            {
                lock (_state.StateGate)
                {
                    if (ReferenceEquals(_state.PendingAbortableSource, pendingAbortable))
                    {
                        _state.PendingAbortableSource = null;
                    }
                }
            }
        }""",
                """        finally
        {
            ClearPendingAbortableSource(pendingAbortable);
        }""",
            ),
            (
                """        lock (BassDeviceGate)
        {
            if (Volatile.Read(ref _state.LoadGeneration) != generation || Stream != createdStream)
            {
                return false;
            }""",
                """        lock (_state.StateGate)
        {
            if (Volatile.Read(ref _state.LoadGeneration) != generation || Stream != createdStream)
            {
                return false;
            }""",
            ),
            (
                """    private bool TryRecoverPlayback(StreamPlayback? playback, bool resumePlayback, bool automatic = false)
    {
        lock (BassDeviceGate)
        {""",
                """    private bool TryRecoverPlayback(StreamPlayback? playback, bool resumePlayback, bool automatic = false)
    {
        if (!TryEnterBassDeviceGate(BassDeviceGateTimeoutMs, out var gate))
            return false;

        try
        {
            return TryRecoverPlaybackLocked(playback, resumePlayback, automatic);
        }
        finally
        {
            ExitBassDeviceGate(gate);
        }
    }

    private bool TryRecoverPlaybackLocked(StreamPlayback? playback, bool resumePlayback, bool automatic)
    {""",
            ),
            (
                "            UpdateActualVolume();\n\n            return !resumePlayback || Resume();\n        }",
                "        UpdateActualVolume();\n\n        return !resumePlayback || Resume();",
            ),
            (
                """        IDisposable? streamSourceOwner;
        IAbortableStreamSource? pendingAbortable;
        lock (BassDeviceGate)
        {""",
                """        IDisposable? streamSourceOwner;
        IAbortableStreamSource? pendingAbortable;
        lock (_state.StateGate)
        {""",
            ),
            (
                """            if (asioOutput != null && OperatingSystem.IsWindows())
            {
                _activeStopStage = "ReleaseAsio";
                lock (BassDeviceGate)
                {
                    asioOutput.ReleaseSource();
                    ReleaseUnusedAsioOutput(asioOutput);
                }
            }""",
                """            if (asioOutput != null && OperatingSystem.IsWindows() &&
                TryEnterBassDeviceGate(BassDeviceGateTimeoutMs, out var asioGate))
            {
                _activeStopStage = "ReleaseAsio";
                try
                {
                    asioOutput.ReleaseSource();
                    ReleaseUnusedAsioOutput(asioOutput);
                }
                finally
                {
                    ExitBassDeviceGate(asioGate);
                }
            }""",
            ),
            (
                """    public static void Free()
    {
        lock (BassDeviceGate)
        {
            if (UsesSystemAudioRoute)
            {
                Bass.Free();
                return;
            }

            ReleaseAllAsioOutputsLocked();

            for (var deviceId = 0; Bass.GetDeviceInfo(deviceId, out var info); deviceId++)
            {
                if (!info.IsInitialized)
                {
                    continue;
                }

                try
                {
                    Bass.CurrentDevice = deviceId;
                    Bass.Free();
                }
                catch
                {
                    // Best-effort shutdown; process exit will release any remaining native handles.
                }
            }
        }
    }""",
                """    public static void Free()
    {
        if (!TryEnterBassDeviceGate(2000, out var gate))
            return;

        try
        {
            if (UsesSystemAudioRoute)
            {
                Bass.Free();
                return;
            }

            ReleaseAllAsioOutputsLocked();

            for (var deviceId = 0; Bass.GetDeviceInfo(deviceId, out var info); deviceId++)
            {
                if (!info.IsInitialized)
                {
                    continue;
                }

                try
                {
                    Bass.CurrentDevice = deviceId;
                    Bass.Free();
                }
                catch
                {
                    // Best-effort shutdown; process exit will release any remaining native handles.
                }
            }
        }
        finally
        {
            ExitBassDeviceGate(gate);
        }
    }""",
            ),
            (
                """        var switched = false;
        lock (BassDeviceGate)
        {""",
                """        var switched = false;
        if (!TryEnterBassDeviceGate(BassDeviceGateTimeoutMs, out var gate))
        {
            LastErrorDetail = $"音频输出设备切换超时，device={deviceId}";
            return false;
        }

        try
        {""",
            ),
            (
                """                LastErrorDetail =
                    $"BASS ChannelSetDevice 失败: device={deviceId}, actualDevice={actualDeviceId}, error={Bass.LastError}";
                return false;
            }
        }

        if (switched)""",
                """                LastErrorDetail =
                    $"BASS ChannelSetDevice 失败: device={deviceId}, actualDevice={actualDeviceId}, error={Bass.LastError}";
                return false;
            }
        }
        finally
        {
            ExitBassDeviceGate(gate);
        }

        if (switched)""",
            ),
        ],
    ):
        changed.append(str(transport_cs.relative_to(REPO_ROOT)))

    # 将位于 finally 块内的状态互斥锁统一调整为 Monitor 对象锁，防止异常/退出路径中作用域未释放导致锁残留。
    finally_lock_patches: list[tuple[Path, str, str]] = [
        (
            simple_audio_dir / "TrackVolumeNormalizer.cs",
            "    private sealed class InflightEstimate\n    {\n        private readonly Lock _gate = new();",
            "    private sealed class InflightEstimate\n    {\n        private readonly object _gate = new();",
        ),
        (
            simple_audio_dir / "Transitions" / "ManagedBassTransitionAnalysisService.cs",
            "    private sealed class InflightAnalysis\n    {\n        private readonly Lock _gate = new();",
            "    private sealed class InflightAnalysis\n    {\n        private readonly object _gate = new();",
        ),
        (
            REPO_ROOT / "src" / "Libraries" / "KaMusic.Core" / "Favorites" / "FavoriteLibraryService.cs",
            "    private readonly Lock _likeCacheStateLock = new();",
            "    private readonly object _likeCacheStateLock = new();",
        ),
        (
            REPO_ROOT / "src" / "Libraries" / "KaMusic.AvaloniaCore" / "Services" / "SettingsService.cs",
            "    private static readonly Lock SaveGate = new();\n    private static readonly Lock ScheduleGate = new();",
            "    private static readonly object SaveGate = new();\n    private static readonly object ScheduleGate = new();",
        ),
        (
            REPO_ROOT / "src" / "Apps" / "KugouAvaloniaPlayer" / "Services" / "TaskbarLyricsService.Windows.cs",
            "    private readonly Lock _sync = new();",
            "    private readonly object _sync = new();",
        ),
        (
            REPO_ROOT / "src" / "Libraries" / "KugouPlayer.ListeningHistory" / "CloudSyncPolicies.cs",
            "    private readonly Func<double> _clock;\n    private readonly Lock _gate = new();",
            "    private readonly Func<double> _clock;\n    private readonly object _gate = new();",
        ),
        (
            REPO_ROOT / "src" / "Libraries" / "KaMusic.LocalRec" / "Pipeline" / "NeteaseHeartbeatSessionBuffer.cs",
            "    private readonly Lock _stateLock = new();",
            "    private readonly object _stateLock = new();",
        ),
    ]
    for path, old, new in finally_lock_patches:
        if replace_in_file(path, [(old, new)]):
            changed.append(str(path.relative_to(REPO_ROOT)))

    return changed


def configure_docs_and_metadata(target_version: str) -> list[str]:
    changed: list[str] = []

    old_slnx = REPO_ROOT / "KugouMusic.NET.slnx"
    new_slnx = REPO_ROOT / f"{PACKAGE_ID}.slnx"
    if old_slnx.exists():
        if new_slnx.exists():
            old_slnx.unlink()
        else:
            old_slnx.rename(new_slnx)
        changed.append(f"{PACKAGE_ID}.slnx")

    license_txt = """MIT License

Copyright (c) 2026 WELL

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
"""
    if write_if_changed(REPO_ROOT / "LICENSE", license_txt):
        changed.append("LICENSE")

    issue_tpl = REPO_ROOT / ".github" / "ISSUE_TEMPLATE" / "错误报告模板.md"
    if replace_in_file(
        issue_tpl,
        [
            ("kg-20260621.log", f"{PACKAGE_ID}-20260621.log"),
            ("%APPDATA%\\kugou\\logs", f"%APPDATA%\\{PACKAGE_ID}\\logs"),
            ("~/.config/kugou/logs", f"~/.config/{PACKAGE_ID}/logs"),
            ("~/Library/Application Support/kugou/logs", f"~/Library/Application Support/{PACKAGE_ID}/logs"),
        ],
    ):
        changed.append(str(issue_tpl.relative_to(REPO_ROOT)))

    readme_txt = f"""<div align="center">
  <img src="src/Apps/KugouAvaloniaPlayer/Assets/wellmusic-logo.png" alt="WELL MUSIC Logo" width="128" />

  <h1>{APP_DISPLAY_NAME}</h1>

  <p>
    <a href="https://dotnet.microsoft.com"><img src="https://img.shields.io/badge/.NET-10.0-blue.svg" alt=".NET 10.0" /></a>
    <a href="LICENSE"><img src="https://img.shields.io/badge/license-MIT-green.svg" alt="License: MIT" /></a>
    <a href="{REPO_URL}/releases"><img src="https://img.shields.io/badge/platform-Windows%20%7C%20Linux%20%7C%20macOS-brightgreen.svg" alt="Platform" /></a>
    <a href="{REPO_URL}/releases"><img src="https://img.shields.io/github/v/release/{REPO_SLUG}" alt="Release" /></a>
  </p>

  <p>
    <a href="{REPO_URL}/releases">下载安装</a>
    ·
    <a href="{REPO_URL}/issues">问题反馈</a>
    ·
    <a href="#核心功能">功能特性</a>
  </p>
</div>

轻量级跨平台桌面音乐播放器，基于 **.NET 10 + Avalonia** 原生桌面架构打造，内置多节点国内高速更新通道与完整本地/在线音乐播放体验。

## 下载与更新

前往 [GitHub Releases]({REPO_URL}/releases) 获取各平台安装与便携包：

- **Windows x64**：`{PACKAGE_ID}-Setup.exe`（安装版）/ `{PACKAGE_ID}-win-x64-Portable.zip`（便携版）
- **Linux x64**：`{PACKAGE_ID}-linux-x64.AppImage`
- **macOS arm64 / x64**：`{PACKAGE_ID}-mac-arm64-Setup.pkg` / `.app.zip`

应用内置多节点国内镜像高速升级通道（6 秒超时无感切换并保留官方 SHA-256 哈希校验），无需额外代理即可在应用内完成检查更新与一键升级。

## 核心功能

- 在线账号登录、每日推荐、排行榜、歌单、歌手与高清音质切换
- 本地音乐库导入、本地歌单管理及 Jellyfin 私有媒体库接入
- 桌面歌词浮窗与 Windows 任务栏歌词联动
- 实时频谱动效、10 段均衡器与平滑音频过渡
- 全平台系统托盘、系统媒体控制（SMTC / MPRIS / NowPlaying）与单实例激活

## 本地构建

```bash
dotnet restore {PACKAGE_ID}.slnx
python scripts/build_config.py
dotnet build {PACKAGE_ID}.slnx -c Release
```

## 更新日志

### v{target_version}

- 完成 {APP_DISPLAY_NAME} 品牌视觉、图标与独立数据目录定制
- 新增应用内多节点国内高速镜像更新模块（6 秒自动故障转移 + 官方 SHA-256 校验）
- 优化设置关于页发行说明实时拉取通道
- 统一桌面端、任务栏歌词进程与 CLI 终端播放器标识配置
- 优化音频设备锁与停播状态锁释放机制，修复长时间播放与切歌时状态锁残留导致的播放假死问题

## 免责声明

本软件仅供个人学习与技术研究使用，所有在线音乐内容版权归原平台及版权方所有，请勿用于商业用途。
"""
    if write_if_changed(REPO_ROOT / "README.md", readme_txt):
        changed.append("README.md")

    return changed


def main() -> int:
    parser = argparse.ArgumentParser(description="WELL MUSIC 自动化集成与构建配置脚本")
    parser.add_argument("--base-version", help="更新基础内核版本号（例如 4.2.4）")
    parser.add_argument("--version", help="显式指定最终发布版本号（例如 4.2.5）")
    parser.add_argument("--bump-patch", action="store_true", help="将当前版本号补丁位递增 1")
    args = parser.parse_args()

    base_ver, target_ver = resolve_version(args.base_version, args.version, args.bump_patch)

    all_changes: list[str] = []
    all_changes.extend(sync_icons())
    if write_mirror_failover_client():
        all_changes.append("src/Libraries/KaMusic.AvaloniaCore/Services/MirrorFailoverClient.cs")
    if write_mirror_downloader():
        all_changes.append("src/Apps/KugouAvaloniaPlayer/Services/GitHubMirrorDownloader.cs")
    all_changes.extend(patch_update_and_release_services())
    all_changes.extend(patch_audio_device_gate())
    all_changes.extend(configure_desktop_app(target_ver))
    all_changes.extend(configure_native_and_installer())
    all_changes.extend(configure_cli(target_ver))
    all_changes.extend(configure_docs_and_metadata(target_ver))

    print(f"[WELL MUSIC] 版本清单: base={base_ver} -> target={target_ver}")
    print(f"[WELL MUSIC] 变更项数量: {len(all_changes)}")
    for item in all_changes:
        print(f"  - {item}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
