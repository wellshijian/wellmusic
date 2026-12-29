using System.Reflection;
using System.Text.Json;

namespace KaMusic.Cli.Services;

internal enum CliInstallSource
{
    Standalone,
    NpmWrapper,
    NpmDirect
}

// 检测 GitHub Releases 最新版本（内置国内加速镜像自动切换），并提供版本比对与状态文案。
internal sealed class TerminalUpdateService
{
    public const int UpdateExitCode = 42;
    public const string ReleasesUrl = "https://github.com/wellshijian/wellmusic/releases";

    private static readonly string[] CheckUrls =
    [
        "https://gh-proxy.com/https://github.com/wellshijian/wellmusic/releases/latest/download/release-notes.json",
        "https://ghfast.top/https://github.com/wellshijian/wellmusic/releases/latest/download/release-notes.json",
        "https://v6.gh-proxy.com/https://github.com/wellshijian/wellmusic/releases/latest/download/release-notes.json",
        "https://ghproxy.net/https://github.com/wellshijian/wellmusic/releases/latest/download/release-notes.json",
        "https://wget.la/https://github.com/wellshijian/wellmusic/releases/latest/download/release-notes.json",
        "https://api.github.com/repos/wellshijian/wellmusic/releases/latest"
    ];

    private static readonly HttpClient SharedHttp = CreateHttpClient();

    public TerminalUpdateService()
    {
        CurrentVersion = ResolveCurrentVersion();
    }

    public string CurrentVersion { get; }
    public string? LatestVersion { get; private set; }
    public bool HasUpdate { get; private set; }
    public bool IsChecking { get; private set; }
    public bool SupportsInPlaceNpmUpdate => false;

    public string DisplayValue =>
        IsChecking
            ? $"v{CurrentVersion} (正在检查...)"
            : HasUpdate && !string.IsNullOrEmpty(LatestVersion)
                ? $"v{CurrentVersion} -> v{LatestVersion} 可更新"
                : !string.IsNullOrEmpty(LatestVersion)
                    ? $"v{CurrentVersion} (已是最新)"
                    : $"v{CurrentVersion}";

    public string HintText =>
        HasUpdate && !string.IsNullOrEmpty(LatestVersion)
            ? $"按 Enter 或快捷键 U 打开 v{LatestVersion} 发布页面"
            : "按 Enter 或快捷键 U 检查最新发行版本";

    private static HttpClient CreateHttpClient()
    {
        var client = new HttpClient
        {
            Timeout = TimeSpan.FromSeconds(6)
        };
        client.DefaultRequestHeaders.UserAgent.ParseAdd("WELL-MUSIC-CLI/1.0");
        return client;
    }

    public static CliInstallSource DetectInstallSource(string? npmWrapperEnv = null, string? processPath = null)
    {
        if (string.Equals(npmWrapperEnv, "1", StringComparison.Ordinal))
        {
            return CliInstallSource.NpmWrapper;
        }

        var path = processPath ?? Environment.ProcessPath ?? string.Empty;
        if (path.Contains("node_modules", StringComparison.OrdinalIgnoreCase))
        {
            return CliInstallSource.NpmDirect;
        }

        return CliInstallSource.Standalone;
    }

    public async Task<(bool HasUpdate, string Message)> CheckForUpdateAsync(CancellationToken ct = default)
    {
        if (IsChecking)
        {
            return (HasUpdate, "正在检查更新...");
        }

        IsChecking = true;
        try
        {
            foreach (var url in CheckUrls)
            {
                try
                {
                    using var resp = await SharedHttp.GetAsync(url, ct);
                    if (!resp.IsSuccessStatusCode)
                    {
                        continue;
                    }

                    await using var stream = await resp.Content.ReadAsStreamAsync(ct);
                    using var doc = await JsonDocument.ParseAsync(stream, cancellationToken: ct);
                    var rawTag = ExtractLatestTag(doc.RootElement);
                    if (string.IsNullOrWhiteSpace(rawTag))
                    {
                        continue;
                    }

                    var latest = NormalizeVersion(rawTag);
                    LatestVersion = latest;
                    HasUpdate = CompareSemVer(latest, CurrentVersion) > 0;
                    return HasUpdate
                        ? (true, $"发现新版本 v{latest}（当前 v{CurrentVersion}），按 U 获取更新")
                        : (false, $"当前已是最新版本 v{CurrentVersion}");
                }
                catch
                {
                    // 超时或异常自动切换下一加速节点
                }
            }

            return (false, "检查更新失败：暂时无法连接更新通道");
        }
        finally
        {
            IsChecking = false;
        }
    }

    private static string? ExtractLatestTag(JsonElement root)
    {
        if (root.ValueKind == JsonValueKind.Array && root.GetArrayLength() > 0)
        {
            var first = root[0];
            if (first.TryGetProperty("tag_name", out var tagProp))
                return tagProp.GetString();
        }
        else if (root.ValueKind == JsonValueKind.Object && root.TryGetProperty("tag_name", out var tagProp))
        {
            return tagProp.GetString();
        }

        return null;
    }

    private static string ResolveCurrentVersion()
    {
        var envVer = Environment.GetEnvironmentVariable("WELLMUSIC_VERSION")?.Trim();
        if (!string.IsNullOrWhiteSpace(envVer))
        {
            return NormalizeVersion(envVer);
        }

        var infoVer = typeof(TerminalUpdateService).Assembly
            .GetCustomAttribute<AssemblyInformationalVersionAttribute>()?.InformationalVersion;
        if (!string.IsNullOrWhiteSpace(infoVer))
        {
            return NormalizeVersion(infoVer);
        }

        var asmVer = typeof(TerminalUpdateService).Assembly.GetName().Version;
        return asmVer != null ? $"{asmVer.Major}.{asmVer.Minor}.{Math.Max(0, asmVer.Build)}" : "5.2.13";
    }

    private static string NormalizeVersion(string raw)
    {
        var clean = raw.TrimStart('v', 'V');
        var plusIdx = clean.IndexOf('+');
        if (plusIdx > 0)
        {
            clean = clean[..plusIdx];
        }

        return clean;
    }

    internal static int CompareSemVer(string a, string b)
    {
        var (coreA, preA) = SplitSemVer(a);
        var (coreB, preB) = SplitSemVer(b);

        var len = Math.Max(coreA.Length, coreB.Length);
        for (var i = 0; i < len; i++)
        {
            var va = i < coreA.Length && int.TryParse(coreA[i], out var na) ? na : 0;
            var vb = i < coreB.Length && int.TryParse(coreB[i], out var nb) ? nb : 0;
            if (va != vb)
            {
                return va.CompareTo(vb);
            }
        }

        if (preA.Length == 0 && preB.Length == 0)
        {
            return 0;
        }

        if (preA.Length == 0)
        {
            return 1;
        }

        if (preB.Length == 0)
        {
            return -1;
        }

        var preLen = Math.Max(preA.Length, preB.Length);
        for (var i = 0; i < preLen; i++)
        {
            if (i >= preA.Length)
            {
                return -1;
            }

            if (i >= preB.Length)
            {
                return 1;
            }

            var idA = preA[i];
            var idB = preB[i];
            var numA = int.TryParse(idA, out var parsedA);
            var numB = int.TryParse(idB, out var parsedB);
            if (numA && numB)
            {
                if (parsedA != parsedB)
                {
                    return parsedA.CompareTo(parsedB);
                }
            }
            else if (numA != numB)
            {
                return numA ? -1 : 1;
            }
            else
            {
                var cmp = string.CompareOrdinal(idA, idB);
                if (cmp != 0)
                {
                    return cmp;
                }
            }
        }

        return 0;
    }

    private static (string[] Core, string[] PreRelease) SplitSemVer(string raw)
    {
        var normalized = NormalizeVersion(raw);
        var dashIdx = normalized.IndexOf('-');
        if (dashIdx < 0)
        {
            return (normalized.Split('.'), []);
        }

        return (normalized[..dashIdx].Split('.'), normalized[(dashIdx + 1)..].Split('.'));
    }
}
