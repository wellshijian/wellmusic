using System;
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
