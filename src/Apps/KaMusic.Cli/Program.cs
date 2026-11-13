using System.Diagnostics;
using System.Text;
using KaMusic.Cli.Services;
using KaMusic.Cli.Tui;
using SimpleAudio;

namespace KaMusic.Cli;

internal static class Program
{
    private static async Task<int> Main(string[] args)
    {
        TerminalRenderer.EnableWindowsVirtualTerminalStatic();
        Console.OutputEncoding = Encoding.UTF8;
        Console.InputEncoding = Encoding.UTF8;

        if (args.Length > 0 &&
            (args.Contains("--self-test", StringComparer.OrdinalIgnoreCase) ||
             args.Contains("--preview-image", StringComparer.OrdinalIgnoreCase)))
        {
            return await CliDiagnostics.RunAsync(args);
        }

        var updateRequested = false;
        SimpleAudioPlayer.Initialize();
        try
        {
            await using var app = new TerminalApp();
            await app.RunAsync();
            updateRequested = app.UpdateRequested;
        }
        finally
        {
            SimpleAudioPlayer.Free();
        }

        if (!updateRequested)
        {
            return 0;
        }

        ShowReleaseUpdatePrompt();
        return 0;
    }

    private static void ShowReleaseUpdatePrompt()
    {
        const string releaseUrl = "https://github.com/wellshijian/wellmusic/releases";
        Console.WriteLine("[wellmusic] 请前往发布页下载最新客户端：https://github.com/wellshijian/wellmusic/releases");
        try
        {
            Process.Start(new ProcessStartInfo { FileName = releaseUrl, UseShellExecute = true });
        }
        catch
        {
            // 忽略无图形环境打开浏览器失败
        }
    }
}
