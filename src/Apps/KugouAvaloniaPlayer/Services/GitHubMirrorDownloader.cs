using System;
using System.Collections.Generic;
using System.IO;
using System.Net.Http;
using System.Net.Http.Headers;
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
    internal sealed record MirrorNode(string Name, string Prefix);

    private static readonly TimeSpan NodeTimeout = TimeSpan.FromSeconds(6);

    internal static readonly MirrorNode[] DefaultNodes =
    [
        new("国内加速节点 1 (gh-proxy)", "https://gh-proxy.com/"),
        new("国内加速节点 2 (ghfast)", "https://ghfast.top/"),
        new("国内加速节点 3 (v6.gh-proxy)", "https://v6.gh-proxy.com/"),
        new("国内加速节点 4 (ghproxy)", "https://ghproxy.net/"),
        new("国内加速节点 5 (wget.la)", "https://wget.la/"),
        new("GitHub 官方直连", "")
    ];

    private static readonly SocketsHttpHandler SharedHandler = new()
    {
        ConnectTimeout = NodeTimeout,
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
        var candidates = BuildCandidateUrls(url);
        Exception? lastException = null;

        foreach (var (nodeName, candidateUrl) in candidates)
        {
            try
            {
                using var request = CreateRequest(candidateUrl, headers);
                using var headerCts = CancellationTokenSource.CreateLinkedTokenSource(cancelToken);
                headerCts.CancelAfter(NodeTimeout);

                using var response = await SharedClient.SendAsync(
                    request,
                    HttpCompletionOption.ResponseHeadersRead,
                    headerCts.Token).ConfigureAwait(false);
                response.EnsureSuccessStatusCode();
                EnsureNotHtmlError(response, candidateUrl);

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
                        readCts.CancelAfter(NodeTimeout);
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
        var candidates = BuildCandidateUrls(url);
        Exception? lastException = null;

        foreach (var (nodeName, candidateUrl) in candidates)
        {
            try
            {
                using var request = CreateRequest(candidateUrl, headers);
                using var cts = new CancellationTokenSource(NodeTimeout);
                using var response = await SharedClient.SendAsync(
                    request,
                    HttpCompletionOption.ResponseHeadersRead,
                    cts.Token).ConfigureAwait(false);
                response.EnsureSuccessStatusCode();
                EnsureNotHtmlError(response, candidateUrl);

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

    public static async Task<string?> FetchStringWithFailoverAsync(
        HttpClient client,
        string url,
        ILogger? logger = null,
        CancellationToken cancellationToken = default)
    {
        foreach (var (nodeName, candidateUrl) in BuildCandidateUrls(url))
        {
            try
            {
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
            }
            catch (OperationCanceledException) when (cancellationToken.IsCancellationRequested)
            {
                throw;
            }
            catch (Exception ex)
            {
                logger?.LogDebug("更新日志通道 [{Node}] 超时或不可用: {Message}", nodeName, ex.Message);
            }
        }

        return null;
    }

    internal static IReadOnlyList<(string NodeName, string Url)> BuildCandidateUrls(string url)
    {
        if (!url.StartsWith("https://github.com/", StringComparison.OrdinalIgnoreCase) &&
            !url.StartsWith("https://raw.githubusercontent.com/", StringComparison.OrdinalIgnoreCase))
        {
            return [("直连", url)];
        }

        var list = new List<(string, string)>(DefaultNodes.Length);
        foreach (var node in DefaultNodes)
        {
            list.Add((node.Name, string.IsNullOrEmpty(node.Prefix) ? url : node.Prefix + url));
        }

        return list;
    }

    private static HttpRequestMessage CreateRequest(string url, IDictionary<string, string>? headers)
    {
        var request = new HttpRequestMessage(HttpMethod.Get, url);
        request.Headers.UserAgent.ParseAdd("WELL-MUSIC/1.0");
        if (headers is not null)
        {
            foreach (var kv in headers)
            {
                request.Headers.TryAddWithoutValidation(kv.Key, kv.Value);
            }
        }

        return request;
    }

    private static void EnsureNotHtmlError(HttpResponseMessage response, string url)
    {
        var mediaType = response.Content.Headers.ContentType?.MediaType;
        if (!string.IsNullOrWhiteSpace(mediaType) &&
            mediaType.Contains("html", StringComparison.OrdinalIgnoreCase) &&
            !url.EndsWith(".html", StringComparison.OrdinalIgnoreCase))
        {
            throw new InvalidOperationException($"节点返回无效 HTML 响应 ({mediaType})");
        }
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
