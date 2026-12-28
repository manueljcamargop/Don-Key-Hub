using System.ComponentModel;
using System.Runtime.CompilerServices;
using DonKeyHub.Core;

namespace DonKeyHub.App.Models;

public sealed class PluginCardViewModel : INotifyPropertyChanged
{
    private bool _isBusy;
    private string? _installedVersion;

    public PluginCardViewModel(PluginEntry entry, string? installedVersion)
    {
        Entry = entry;
        _installedVersion = installedVersion;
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
