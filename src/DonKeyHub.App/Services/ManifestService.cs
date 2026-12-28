using System.Net.Http;
using System.Text.Json;
using DonKeyHub.Core;

namespace DonKeyHub.App.Services;

public sealed class ManifestService
{
    private static readonly HttpClient Http = new()
    {
        Timeout = TimeSpan.FromSeconds(15)
    };

    static ManifestService()
    {
        Http.DefaultRequestHeaders.UserAgent.ParseAdd("DonKeyHub/1.0");
    }

    public async Task<PluginManifest> FetchAsync(CancellationToken ct = default)
    {
        var json = await Http.GetStringAsync(HubConstants.ManifestUrl, ct);
        return JsonSerializer.Deserialize<PluginManifest>(json, PluginManifest.JsonOptions)
               ?? new PluginManifest();
    }
}
