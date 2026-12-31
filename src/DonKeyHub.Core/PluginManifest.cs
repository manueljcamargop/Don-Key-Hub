using System.Text.Json;
using System.Text.Json.Serialization;

namespace DonKeyHub.Core;

public sealed class PluginManifest
{
    [JsonPropertyName("schemaVersion")]
    public int SchemaVersion { get; set; } = 1;

    [JsonPropertyName("updatedAt")]
    public string UpdatedAt { get; set; } = string.Empty;

    [JsonPropertyName("publisher")]
    public string Publisher { get; set; } = string.Empty;

    [JsonPropertyName("plugins")]
    public List<PluginEntry> Plugins { get; set; } = [];

    public static readonly JsonSerializerOptions JsonOptions = new()
    {
        PropertyNameCaseInsensitive = true,
        WriteIndented = true
    };

    public static readonly JsonSerializerOptions CompactJsonOptions = new()
    {
        PropertyNameCaseInsensitive = true,
        WriteIndented = false
    };
}

public sealed class PluginEntry
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;

    [JsonPropertyName("category")]
    public string Category { get; set; } = string.Empty;

    [JsonPropertyName("repository")]
    public string Repository { get; set; } = string.Empty;

    [JsonPropertyName("vst3BundleName")]
    public string Vst3BundleName { get; set; } = string.Empty;

    [JsonPropertyName("latestVersion")]
    public string LatestVersion { get; set; } = string.Empty;

    [JsonPropertyName("windows")]
    public WindowsAsset Windows { get; set; } = new();

    [JsonPropertyName("changelog")]
    public string Changelog { get; set; } = string.Empty;

    [JsonPropertyName("samplePacks")]
    public List<SamplePackEntry> SamplePacks { get; set; } = [];
}

public sealed class SamplePackEntry
{
    [JsonPropertyName("id")]
    public string Id { get; set; } = string.Empty;

    [JsonPropertyName("name")]
    public string Name { get; set; } = string.Empty;

    [JsonPropertyName("url")]
    public string Url { get; set; } = string.Empty;

    [JsonPropertyName("targetSubdir")]
    public string TargetSubdir { get; set; } = string.Empty;

    [JsonPropertyName("detectPath")]
    public string DetectPath { get; set; } = string.Empty;

    [JsonPropertyName("detectPattern")]
    public string DetectPattern { get; set; } = string.Empty;

    [JsonPropertyName("sha256")]
    public string Sha256 { get; set; } = string.Empty;

    [JsonPropertyName("sha1")]
    public string Sha1 { get; set; } = string.Empty;

    [JsonPropertyName("generateSfz")]
    public string GenerateSfz { get; set; } = string.Empty;

    [JsonPropertyName("sizeMb")]
    public int SizeMb { get; set; }

    [JsonPropertyName("license")]
    public string License { get; set; } = string.Empty;
}

public sealed class WindowsAsset
{
    [JsonPropertyName("vst3ZipUrl")]
    public string Vst3ZipUrl { get; set; } = string.Empty;

    [JsonPropertyName("sha256Url")]
    public string Sha256Url { get; set; } = string.Empty;

    [JsonPropertyName("sha256")]
    public string Sha256 { get; set; } = string.Empty;
}
