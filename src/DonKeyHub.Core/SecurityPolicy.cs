using System.Security.Cryptography;
using System.Text.RegularExpressions;

namespace DonKeyHub.Core;

public static partial class SecurityPolicy
{
    [GeneratedRegex("^[a-fA-F0-9]{64}$")]
    private static partial Regex Sha256HexRegex();

    public static bool IsAllowedDownloadUrl(string url)
    {
        if (!Uri.TryCreate(url, UriKind.Absolute, out var uri))
            return false;

        if (uri.Scheme != Uri.UriSchemeHttps)
            return false;

        var normalized = uri.AbsoluteUri;
        return normalized.StartsWith(HubConstants.AllowedGitHubPrefix, StringComparison.OrdinalIgnoreCase)
            || normalized.StartsWith(HubConstants.AllowedRawPrefix, StringComparison.OrdinalIgnoreCase);
    }

    public static bool IsAllowedRedirectHost(Uri uri)
    {
        if (uri.Scheme != Uri.UriSchemeHttps)
            return false;

        var host = uri.Host;
        return host.Equals("github.com", StringComparison.OrdinalIgnoreCase)
            || host.Equals("raw.githubusercontent.com", StringComparison.OrdinalIgnoreCase)
            || host.Equals("objects.githubusercontent.com", StringComparison.OrdinalIgnoreCase)
            || host.EndsWith(".githubusercontent.com", StringComparison.OrdinalIgnoreCase);
    }

    public static bool IsSafeVst3BundleName(string bundleName)
    {
        if (string.IsNullOrWhiteSpace(bundleName))
            return false;
        if (!bundleName.EndsWith(".vst3", StringComparison.OrdinalIgnoreCase))
            return false;
        if (!bundleName.StartsWith("Don", StringComparison.OrdinalIgnoreCase))
            return false;
        if (bundleName.Contains("..", StringComparison.Ordinal))
            return false;
        if (bundleName.IndexOfAny(['/', '\\', ':', '*', '?', '"', '<', '>', '|']) >= 0)
            return false;

        return bundleName == Path.GetFileName(bundleName);
    }

    public static string? ExtractSha256FromText(string text)
    {
        if (string.IsNullOrWhiteSpace(text))
            return null;

        var firstToken = text.Trim().Split([' ', '\t', '\r', '\n'], StringSplitOptions.RemoveEmptyEntries).FirstOrDefault();
        return firstToken is not null && Sha256HexRegex().IsMatch(firstToken)
            ? firstToken.ToLowerInvariant()
            : null;
    }

    public static async Task<string> ComputeFileSha256Async(string filePath, CancellationToken ct)
    {
        await using var stream = File.OpenRead(filePath);
        var hash = await SHA256.HashDataAsync(stream, ct);
        return Convert.ToHexString(hash).ToLowerInvariant();
    }

    public static bool IsPathInsideDirectory(string candidatePath, string baseDirectory)
    {
        var fullBase = Path.GetFullPath(baseDirectory).TrimEnd(Path.DirectorySeparatorChar, Path.AltDirectorySeparatorChar)
                       + Path.DirectorySeparatorChar;
        var fullCandidate = Path.GetFullPath(candidatePath);
        return fullCandidate.StartsWith(fullBase, StringComparison.OrdinalIgnoreCase);
    }
}
