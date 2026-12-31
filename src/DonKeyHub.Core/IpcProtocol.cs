using System.Text.Json.Serialization;

namespace DonKeyHub.Core;

public static class HubConstants
{
    public const string PipeName = "DonKeyHub.Updater.v1";
    public const string ServiceName = "DonKeyUpdaterService";
    public const string ManifestUrl =
        "https://raw.githubusercontent.com/manueljcamargop/Don-Key-Hub/main/plugins-manifest.json";
    public const string AllowedGitHubPrefix = "https://github.com/manueljcamargop/";
    public const string AllowedRawPrefix = "https://raw.githubusercontent.com/manueljcamargop/";
    public const string Vst3CommonDir = @"C:\Program Files\Common Files\VST3";
    public const string ProgramDataDir = @"C:\ProgramData\Don-Key";
    public const string InstalledDbPath = @"C:\ProgramData\Don-Key\installed.json";
    public const string InstalledSamplesDbPath = @"C:\ProgramData\Don-Key\installed-samples.json";
    public const string PianoSamplesDir = @"C:\ProgramData\DonKeyPiano\Samples";
    public static readonly string[] AllowedSampleUrlPrefixes =
    [
        "https://freepats.zenvoid.org/Piano/",
        "https://archive.org/download/httpswww.ir.isas.jaxa.jpcyamauchaccuratesalamander/",
        "https://archive.org/download/bitKlavierGrand_"
    ];
}

public enum UpdaterCommand
{
    Ping,
    Status,
    InstallOrUpdate,
    Uninstall,
    InstallSamples
}

public sealed class UpdaterRequest
{
    [JsonPropertyName("command")]
    public UpdaterCommand Command { get; set; }

    [JsonPropertyName("pluginId")]
    public string? PluginId { get; set; }
}

public sealed class UpdaterResponse
{
    [JsonPropertyName("ok")]
    public bool Ok { get; set; }

    [JsonPropertyName("message")]
    public string Message { get; set; } = string.Empty;

    [JsonPropertyName("installed")]
    public Dictionary<string, InstalledPluginRecord>? Installed { get; set; }

    [JsonPropertyName("installedSamplePackIds")]
    public List<string>? InstalledSamplePackIds { get; set; }
}

public sealed class InstalledPluginRecord
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = string.Empty;

    [JsonPropertyName("version")]
    public string Version { get; set; } = string.Empty;

    [JsonPropertyName("vst3BundleName")]
    public string Vst3BundleName { get; set; } = string.Empty;

    [JsonPropertyName("installedAtUtc")]
    public string InstalledAtUtc { get; set; } = string.Empty;
}
