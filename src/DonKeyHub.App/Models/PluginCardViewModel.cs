using System.ComponentModel;
using System.Runtime.CompilerServices;
using DonKeyHub.Core;

namespace DonKeyHub.App.Models;

public sealed class PluginCardViewModel : INotifyPropertyChanged
{
    private bool _isBusy;
    private bool _isSamplesBusy;
    private string? _installedVersion;
    private HashSet<string> _installedSamplePackIds;

    public PluginCardViewModel(PluginEntry entry, string? installedVersion, IEnumerable<string>? installedSamplePackIds = null)
    {
        Entry = entry;
        _installedVersion = installedVersion;
        _installedSamplePackIds = installedSamplePackIds is null
            ? new(StringComparer.OrdinalIgnoreCase)
            : new(installedSamplePackIds, StringComparer.OrdinalIgnoreCase);
    }

    public PluginEntry Entry { get; }

    public string Id => Entry.Id;
    public string Name => Entry.Name;
    public string Category => Entry.Category;
    public string CategoryLabel => Category.Equals("Effect", StringComparison.OrdinalIgnoreCase) ? "Efecto" : "Instrumento";
    public string IconGlyph => Category.Equals("Effect", StringComparison.OrdinalIgnoreCase) ? "EQ" : "PN";
    public string LatestVersion => Entry.LatestVersion;
    public string Changelog => string.IsNullOrWhiteSpace(Entry.Changelog) ? "Sin notas de versión." : Entry.Changelog;
    public string ReleaseUrl => $"https://github.com/{Entry.Repository}/releases/latest";

    public bool HasSamplePacks => Entry.SamplePacks.Count > 0;
    public int TotalSamplePacks => Entry.SamplePacks.Count;
    public int InstalledSampleCount => Entry.SamplePacks.Count(sp => _installedSamplePackIds.Contains(sp.Id));
    public bool AllSamplesInstalled => HasSamplePacks && InstalledSampleCount >= TotalSamplePacks;
    public int TotalSamplesSizeMb => Entry.SamplePacks.Sum(sp => sp.SizeMb);
    public string TotalSamplesSizeText => TotalSamplesSizeMb >= 1024
        ? $"{TotalSamplesSizeMb / 1024.0:0.0} GB"
        : $"{TotalSamplesSizeMb} MB";

    public string SamplesTooltip
    {
        get
        {
            if (!HasSamplePacks) return string.Empty;
            var lines = Entry.SamplePacks.Select(p =>
            {
                var mark = _installedSamplePackIds.Contains(p.Id) ? "✓" : "○";
                return $"{mark} {p.Name} (~{p.SizeMb} MB · {p.License})";
            });
            return $"Bancos de samples ({InstalledSampleCount}/{TotalSamplePacks} · ~{TotalSamplesSizeText}):\n" +
                   string.Join("\n", lines) +
                   "\n\nNota: Concert Grand D usa más RAM (1–2+ GB).";
        }
    }

    public void UpdateInstalledSamplePackIds(IEnumerable<string> ids)
    {
        _installedSamplePackIds = new(ids, StringComparer.OrdinalIgnoreCase);
        OnPropertyChanged(nameof(InstalledSampleCount));
        OnPropertyChanged(nameof(AllSamplesInstalled));
        OnPropertyChanged(nameof(CanInstallSamples));
        OnPropertyChanged(nameof(SamplesActionLabel));
        OnPropertyChanged(nameof(SamplesTooltip));
    }

    public bool IsSamplesBusy
    {
        get => _isSamplesBusy;
        set
        {
            if (_isSamplesBusy == value) return;
            _isSamplesBusy = value;
            OnPropertyChanged();
            OnPropertyChanged(nameof(CanInstallSamples));
            OnPropertyChanged(nameof(SamplesActionLabel));
        }
    }

    public bool CanInstallSamples => HasSamplePacks && !IsSamplesBusy && !AllSamplesInstalled;

    public string SamplesActionLabel =>
        IsSamplesBusy ? "Bajando..." :
        AllSamplesInstalled ? "Samples ✓" :
        InstalledSampleCount > 0 ? $"Samples ({InstalledSampleCount}/{TotalSamplePacks})" :
        "Bajar samples";

    public string? InstalledVersion
    {
        get => _installedVersion;
        set
        {
            if (_installedVersion == value) return;
            _installedVersion = value;
            OnPropertyChanged();
            OnPropertyChanged(nameof(IsInstalled));
            OnPropertyChanged(nameof(HasUpdate));
            OnPropertyChanged(nameof(ActionLabel));
            OnPropertyChanged(nameof(VersionSummary));
            OnPropertyChanged(nameof(NeedsPrimaryAccent));
        }
    }

    public bool IsBusy
    {
        get => _isBusy;
        set
        {
            if (_isBusy == value) return;
            _isBusy = value;
            OnPropertyChanged();
            OnPropertyChanged(nameof(CanAct));
            OnPropertyChanged(nameof(ActionLabel));
        }
    }

    public bool IsInstalled => !string.IsNullOrWhiteSpace(InstalledVersion);

    public bool IsDetectedOnly => string.Equals(InstalledVersion, "detectado", StringComparison.OrdinalIgnoreCase);

    public bool HasUpdate => IsInstalled && !IsDetectedOnly && IsNewerVersion(LatestVersion, InstalledVersion!);

    public bool NeedsPrimaryAccent => HasUpdate;

    public bool CanAct => !IsBusy && (!IsInstalled || HasUpdate || IsDetectedOnly);

    public string ActionLabel =>
        IsBusy ? "Procesando..." :
        HasUpdate ? "Actualizar" :
        IsDetectedOnly ? "Reinstalar" :
        IsInstalled ? "Al día" :
        "Instalar";

    public string VersionSummary =>
        HasUpdate ? $"Instalada v{InstalledVersion}  →  Disponible v{LatestVersion}" :
        IsDetectedOnly ? $"Instalado (detectado en VST3) · Disponible v{LatestVersion}" :
        IsInstalled ? $"Instalada v{InstalledVersion} · Actualizado" :
        $"v{LatestVersion} · No instalado";

    public event PropertyChangedEventHandler? PropertyChanged;

    private void OnPropertyChanged([CallerMemberName] string? propertyName = null)
        => PropertyChanged?.Invoke(this, new PropertyChangedEventArgs(propertyName));

    private static bool IsNewerVersion(string latest, string installed)
    {
        if (Version.TryParse(latest.TrimStart('v', 'V'), out var l) &&
            Version.TryParse(installed.TrimStart('v', 'V'), out var i))
        {
            return l > i;
        }
        return !string.Equals(latest.TrimStart('v', 'V'), installed.TrimStart('v', 'V'), StringComparison.OrdinalIgnoreCase);
    }
}
