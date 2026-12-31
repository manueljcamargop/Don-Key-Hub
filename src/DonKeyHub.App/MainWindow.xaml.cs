using System.Diagnostics;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Media;
using DonKeyHub.App.Models;
using DonKeyHub.App.Services;
using DonKeyHub.Core;

namespace DonKeyHub.App;

public partial class MainWindow : Window
{
    private readonly ManifestService _manifestService = new();
    private readonly UpdaterClient _updaterClient = new();
    private readonly List<PluginCardViewModel> _allPlugins = [];

    private string _activeNav = "Catalog";
    private string _activeFilter = "All";

    public MainWindow()
    {
        InitializeComponent();
        var ver = typeof(MainWindow).Assembly.GetName().Version;
        if (ver is not null)
            Title = $"Don-Key Hub v{ver.Major}.{ver.Minor}.{ver.Build}";
        Loaded += async (_, _) => await RefreshAllAsync();
    }

    private async Task RefreshAllAsync()
    {
        FooterStatusText.Text = "Actualizando catálogo y estado del servicio...";
        UpdateNavStyles();
        UpdateFilterStyles();

        var ping = await _updaterClient.SendAsync(new UpdaterRequest { Command = UpdaterCommand.Status });
        var serviceOnline = ping.Ok;
        UpdateServiceBadge(serviceOnline);

        Dictionary<string, InstalledPluginRecord> installed = ping.Installed ?? new(StringComparer.OrdinalIgnoreCase);
        var installedSampleIds = ping.InstalledSamplePackIds ?? [];

        try
        {
            var manifest = await _manifestService.FetchAsync();
            _allPlugins.Clear();
            foreach (var entry in manifest.Plugins)
            {
                installed.TryGetValue(entry.Id, out var rec);
                _allPlugins.Add(new PluginCardViewModel(entry, rec?.Version, installedSampleIds));
            }

            UpdateUpdatesBadge();
            ApplyFilters();
            FooterStatusText.Text = serviceOnline
                ? "Listo · Verificación SHA-256 activa"
                : "Catálogo cargado · Instala/inicia DonKeyUpdaterService para aplicar cambios sin clave";
        }
        catch (Exception ex)
        {
            FooterStatusText.Text = $"No se pudo cargar el catálogo: {ex.Message}";
        }
    }

    private void UpdateServiceBadge(bool online)
    {
        if (online)
        {
            ServiceBadge.Background = (Brush)FindResource("SuccessBgBrush");
            ServiceDot.Fill = (Brush)FindResource("SuccessFgBrush");
            ServiceStatusText.Foreground = (Brush)FindResource("SuccessFgBrush");
            ServiceStatusText.Text = "Servicio activo";
        }
        else
        {
            ServiceBadge.Background = new SolidColorBrush(Color.FromRgb(59, 25, 25));
            ServiceDot.Fill = (Brush)FindResource("DangerFgBrush");
            ServiceStatusText.Foreground = (Brush)FindResource("DangerFgBrush");
            ServiceStatusText.Text = "Servicio inactivo";
        }
    }

    private void UpdateUpdatesBadge()
    {
        var count = _allPlugins.Count(p => p.HasUpdate);
        UpdatesCountText.Text = count.ToString();
        UpdatesCountBadge.Visibility = count > 0 ? Visibility.Visible : Visibility.Collapsed;
    }

    private void ApplyFilters()
    {
        IEnumerable<PluginCardViewModel> query = _allPlugins;

        if (_activeNav == "Installed")
            query = query.Where(p => p.IsInstalled);
        else if (_activeNav == "Updates")
            query = query.Where(p => p.HasUpdate);

        if (_activeFilter == "Effect")
            query = query.Where(p => p.Category.Equals("Effect", StringComparison.OrdinalIgnoreCase));
        else if (_activeFilter == "Instrument")
            query = query.Where(p => p.Category.Equals("Instrument", StringComparison.OrdinalIgnoreCase));

        var list = query.ToList();
        PluginsItemsControl.ItemsSource = list;
        EmptyStateText.Visibility = list.Count == 0 ? Visibility.Visible : Visibility.Collapsed;
    }

    private void UpdateNavStyles()
    {
        HighlightNav(NavCatalogButton, _activeNav == "Catalog");
        HighlightNav(NavInstalledButton, _activeNav == "Installed");
        HighlightNav(NavUpdatesButton, _activeNav == "Updates");
    }

    private void HighlightNav(Button button, bool active)
    {
        button.Background = active ? (Brush)FindResource("CardBrush") : Brushes.Transparent;
        button.Foreground = active ? (Brush)FindResource("TextPrimaryBrush") : (Brush)FindResource("TextSecondaryBrush");
    }

    private void UpdateFilterStyles()
    {
        HighlightFilter(FilterAllButton, _activeFilter == "All");
        HighlightFilter(FilterEffectsButton, _activeFilter == "Effect");
        HighlightFilter(FilterInstrumentsButton, _activeFilter == "Instrument");
    }

    private void HighlightFilter(Button button, bool active)
    {
        button.Background = active ? (Brush)FindResource("AccentBrush") : Brushes.Transparent;
        button.Foreground = active ? new SolidColorBrush(Color.FromRgb(20, 20, 23)) : (Brush)FindResource("TextPrimaryBrush");
        button.BorderThickness = active ? new Thickness(0) : new Thickness(1);
    }

    private async void RefreshButton_Click(object sender, RoutedEventArgs e) => await RefreshAllAsync();

    private void NavCatalog_Click(object sender, RoutedEventArgs e) { _activeNav = "Catalog"; UpdateNavStyles(); ApplyFilters(); }
    private void NavInstalled_Click(object sender, RoutedEventArgs e) { _activeNav = "Installed"; UpdateNavStyles(); ApplyFilters(); }
    private void NavUpdates_Click(object sender, RoutedEventArgs e) { _activeNav = "Updates"; UpdateNavStyles(); ApplyFilters(); }

    private void FilterAll_Click(object sender, RoutedEventArgs e) { _activeFilter = "All"; UpdateFilterStyles(); ApplyFilters(); }
    private void FilterEffects_Click(object sender, RoutedEventArgs e) { _activeFilter = "Effect"; UpdateFilterStyles(); ApplyFilters(); }
    private void FilterInstruments_Click(object sender, RoutedEventArgs e) { _activeFilter = "Instrument"; UpdateFilterStyles(); ApplyFilters(); }

    private async void InstallOrUpdateButton_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not Button { Tag: PluginCardViewModel vm }) return;
        vm.IsBusy = true;
        FooterStatusText.Text = $"Descargando y verificando {vm.Name} v{vm.LatestVersion}...";
        try
        {
            var res = await _updaterClient.SendAsync(new UpdaterRequest
            {
                Command = UpdaterCommand.InstallOrUpdate,
                PluginId = vm.Id
            }, connectTimeoutMs: 5000);

            if (res.Ok && res.Installed is not null && res.Installed.TryGetValue(vm.Id, out var rec))
            {
                vm.InstalledVersion = rec.Version;
                UpdateUpdatesBadge();
                ApplyFilters();
                FooterStatusText.Text = res.Message;
            }
            else
            {
                FooterStatusText.Text = res.Message;
                MessageBox.Show(this, res.Message, "Don-Key Hub", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        }
        finally
        {
            vm.IsBusy = false;
        }
    }

    private async void UninstallButton_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not Button { Tag: PluginCardViewModel vm }) return;
        var confirm = MessageBox.Show(
            this,
            $"¿Desinstalar {vm.Name}?",
            "Don-Key Hub",
            MessageBoxButton.YesNo,
            MessageBoxImage.Question);
        if (confirm != MessageBoxResult.Yes) return;

        vm.IsBusy = true;
        FooterStatusText.Text = $"Desinstalando {vm.Name}...";
        try
        {
            var res = await _updaterClient.SendAsync(new UpdaterRequest
            {
                Command = UpdaterCommand.Uninstall,
                PluginId = vm.Id
            });

            if (res.Ok)
            {
                vm.InstalledVersion = null;
                UpdateUpdatesBadge();
                ApplyFilters();
                FooterStatusText.Text = res.Message;
            }
            else
            {
                FooterStatusText.Text = res.Message;
                MessageBox.Show(this, res.Message, "Don-Key Hub", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        }
        finally
        {
            vm.IsBusy = false;
        }
    }

    private async void InstallSamplesButton_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not Button { Tag: PluginCardViewModel vm } || !vm.HasSamplePacks) return;

        var packLines = string.Join("\n", vm.Entry.SamplePacks.Select(p => $"• {p.Name} (~{p.SizeMb} MB · {p.License})"));
        var confirm = MessageBox.Show(
            this,
            $"Se descargarán e instalarán los bancos faltantes de {vm.Name} (~{vm.TotalSamplesSizeText} en total si no tienes ninguno):\n\n" +
            $"{packLines}\n\n" +
            $"Destino: {HubConstants.PianoSamplesDir}\n" +
            "Aviso: Concert Grand D (bitKlavier) consume mucha más RAM al cargarse (1–2+ GB).\n\n" +
            "¿Continuar?",
            "Descargar samples — Don-Key Hub",
            MessageBoxButton.YesNo,
            MessageBoxImage.Information);
        if (confirm != MessageBoxResult.Yes) return;

        vm.IsSamplesBusy = true;
        FooterStatusText.Text = $"Descargando samples de {vm.Name} (puede tardar varios minutos)...";
        try
        {
            var res = await _updaterClient.SendAsync(new UpdaterRequest
            {
                Command = UpdaterCommand.InstallSamples,
                PluginId = vm.Id
            }, connectTimeoutMs: 5000);

            if (res.InstalledSamplePackIds is not null)
                vm.UpdateInstalledSamplePackIds(res.InstalledSamplePackIds);

            FooterStatusText.Text = res.Message;
            MessageBox.Show(
                this,
                res.Message,
                "Don-Key Hub",
                MessageBoxButton.OK,
                res.Ok ? MessageBoxImage.Information : MessageBoxImage.Warning);
        }
        finally
        {
            vm.IsSamplesBusy = false;
        }
    }

    private void ChangelogButton_Click(object sender, RoutedEventArgs e)
    {
        if (sender is not Button { Tag: PluginCardViewModel vm }) return;
        try
        {
            Process.Start(new ProcessStartInfo(vm.ReleaseUrl) { UseShellExecute = true });
        }
        catch (Exception ex)
        {
            MessageBox.Show(this, $"No se pudo abrir el enlace: {ex.Message}", "Don-Key Hub", MessageBoxButton.OK, MessageBoxImage.Warning);
        }
    }

    private void SettingsButton_Click(object sender, RoutedEventArgs e)
    {
        MessageBox.Show(
            this,
            $"Carpeta VST3: {HubConstants.Vst3CommonDir}\n" +
            $"Samples de Piano: {HubConstants.PianoSamplesDir}\n" +
            $"Servicio: {HubConstants.ServiceName}\n" +
            $"Manifiesto: {HubConstants.ManifestUrl}",
            "Ajustes — Don-Key Hub",
            MessageBoxButton.OK,
            MessageBoxImage.Information);
    }
}
