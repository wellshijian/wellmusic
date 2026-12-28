using System;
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
internal static class MirrorFailoverClient
{
    internal sealed record MirrorNode(string Name, string Prefix);

    internal static readonly TimeSpan NodeTimeout = TimeSpan.FromSeconds(6);

    internal static readonly MirrorNode[] DefaultNodes =
    [
        new("国内加速节点 1 (gh-proxy)", "https://gh-proxy.com/"),
        new("国内加速节点 2 (ghfast)", "https://ghfast.top/"),
        new("国内加速节点 3 (v6.gh-proxy)", "https://v6.gh-proxy.com/"),
        new("国内加速节点 4 (ghproxy)", "https://ghproxy.net/"),
        new("国内加速节点 5 (wget.la)", "https://wget.la/"),
        new("GitHub 官方直连", "")
    ];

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

    internal static HttpRequestMessage CreateRequest(string url, IDictionary<string, string>? headers = null)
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

    internal static void EnsureNotHtmlError(HttpResponseMessage response, string url)
    {
        var mediaType = response.Content.Headers.ContentType?.MediaType;
        if (!string.IsNullOrWhiteSpace(mediaType) &&
            mediaType.Contains("html", StringComparison.OrdinalIgnoreCase) &&
            !url.EndsWith(".html", StringComparison.OrdinalIgnoreCase))
        {
            throw new InvalidOperationException($"节点返回无效 HTML 响应 ({mediaType})");
        }
    }

    internal static async Task<string?> FetchStringWithFailoverAsync(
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
                logger?.LogDebug("镜像通道 [{Node}] 超时或不可用: {Message}", nodeName, ex.Message);
            }
        }

        return null;
    }
}
