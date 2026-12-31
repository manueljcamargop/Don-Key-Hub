using System.IO.Compression;
using System.Text.Json;
using DonKeyHub.Core;

namespace DonKeyUpdaterService;

public sealed class PluginInstaller(ILogger<PluginInstaller> logger)
{
    private readonly SemaphoreSlim _operationLock = new(1, 1);

    private static HttpClient CreateSafeHttpClient()
    {
        var handler = new HttpClientHandler
        {
            AllowAutoRedirect = false
        };
        var client = new HttpClient(handler)
        {
            Timeout = TimeSpan.FromMinutes(10)
        };
        client.DefaultRequestHeaders.UserAgent.ParseAdd("DonKeyUpdaterService/1.0");
        return client;
    }

    public Dictionary<string, InstalledPluginRecord> LoadInstalled()
    {
        try
        {
            if (!File.Exists(HubConstants.InstalledDbPath))
                return new(StringComparer.OrdinalIgnoreCase);

            var json = File.ReadAllText(HubConstants.InstalledDbPath);
            var data = JsonSerializer.Deserialize<Dictionary<string, InstalledPluginRecord>>(json, PluginManifest.JsonOptions);
            return data is null
                ? new(StringComparer.OrdinalIgnoreCase)
                : new(data, StringComparer.OrdinalIgnoreCase);
        }
        catch (Exception ex)
        {
            logger.LogWarning(ex, "Could not read installed plugin database.");
            return new(StringComparer.OrdinalIgnoreCase);
        }
    }

    private static void SaveInstalled(Dictionary<string, InstalledPluginRecord> records)
    {
        Directory.CreateDirectory(HubConstants.ProgramDataDir);
        var json = JsonSerializer.Serialize(records, PluginManifest.JsonOptions);
        var tmp = HubConstants.InstalledDbPath + ".tmp";
        File.WriteAllText(tmp, json);
        File.Move(tmp, HubConstants.InstalledDbPath, overwrite: true);
    }

    public async Task<(Dictionary<string, InstalledPluginRecord> Installed, List<string> InstalledSamplePackIds)> GetStatusAsync(CancellationToken ct)
    {
        var installed = LoadInstalled();
        PluginManifest? manifest = null;
        try
        {
            using var http = CreateSafeHttpClient();
            var manifestJson = await DownloadStringWithPolicyAsync(http, HubConstants.ManifestUrl, ct);
            manifest = JsonSerializer.Deserialize<PluginManifest>(manifestJson, PluginManifest.JsonOptions);
        }
        catch (Exception ex)
        {
            logger.LogDebug(ex, "Could not fetch manifest during status scan.");
        }

        if (manifest is not null && Directory.Exists(HubConstants.Vst3CommonDir))
        {
            foreach (var plugin in manifest.Plugins)
            {
                if (installed.ContainsKey(plugin.Id))
                    continue;
                if (!SecurityPolicy.IsSafeVst3BundleName(plugin.Vst3BundleName))
                    continue;

                var bundlePath = Path.Combine(HubConstants.Vst3CommonDir, plugin.Vst3BundleName);
                if (!Directory.Exists(bundlePath))
                    continue;

                var detectedVersion = TryReadVst3Version(bundlePath) ?? "detectado";
                installed[plugin.Id] = new InstalledPluginRecord
                {
                    Id = plugin.Id,
                    Version = detectedVersion,
                    Vst3BundleName = plugin.Vst3BundleName,
                    InstalledAtUtc = DateTime.UtcNow.ToString("O")
                };
            }
        }

        var samplePackIds = SamplePackSupport.DetectInstalledSamplePackIds(manifest);
        return (installed, samplePackIds);
    }

    private static string? TryReadVst3Version(string bundlePath)
    {
        try
        {
            var innerDir = Path.Combine(bundlePath, "Contents", "x86_64-win");
            var binary = Directory.Exists(innerDir)
                ? Directory.GetFiles(innerDir, "*.vst3").FirstOrDefault()
                : null;
            if (binary is null)
                return null;

            var info = System.Diagnostics.FileVersionInfo.GetVersionInfo(binary);
            if (info.ProductMajorPart > 0 || info.ProductMinorPart > 0 || info.ProductBuildPart > 0)
                return $"{info.ProductMajorPart}.{info.ProductMinorPart}.{info.ProductBuildPart}";
            if (info.FileMajorPart > 0 || info.FileMinorPart > 0 || info.FileBuildPart > 0)
                return $"{info.FileMajorPart}.{info.FileMinorPart}.{info.FileBuildPart}";
        }
        catch
        {
            // best effort
        }
        return null;
    }

    public async Task<UpdaterResponse> InstallOrUpdateAsync(string pluginId, CancellationToken ct)
    {
        if (string.IsNullOrWhiteSpace(pluginId))
            return new UpdaterResponse { Ok = false, Message = "Falta pluginId." };

        await _operationLock.WaitAsync(ct);
        string? tempRoot = null;
        try
        {
            using var http = CreateSafeHttpClient();

            var manifestJson = await DownloadStringWithPolicyAsync(http, HubConstants.ManifestUrl, ct);
            var manifest = JsonSerializer.Deserialize<PluginManifest>(manifestJson, PluginManifest.JsonOptions);
            var plugin = manifest?.Plugins.FirstOrDefault(p => p.Id.Equals(pluginId, StringComparison.OrdinalIgnoreCase));
            if (plugin is null)
                return new UpdaterResponse { Ok = false, Message = $"Plugin '{pluginId}' no encontrado en el manifiesto oficial." };

            if (!SecurityPolicy.IsSafeVst3BundleName(plugin.Vst3BundleName))
                return new UpdaterResponse { Ok = false, Message = "Nombre de bundle VST3 no permitido por política de seguridad." };

            if (!SecurityPolicy.IsAllowedDownloadUrl(plugin.Windows.Vst3ZipUrl))
                return new UpdaterResponse { Ok = false, Message = "URL de descarga rechazada por política de seguridad." };

            var expectedSha = SecurityPolicy.ExtractSha256FromText(plugin.Windows.Sha256);
            if (expectedSha is null)
            {
                if (!SecurityPolicy.IsAllowedDownloadUrl(plugin.Windows.Sha256Url))
                    return new UpdaterResponse { Ok = false, Message = "Falta hash SHA-256 oficial para verificar el paquete." };

                var shaText = await DownloadStringWithPolicyAsync(http, plugin.Windows.Sha256Url, ct);
                expectedSha = SecurityPolicy.ExtractSha256FromText(shaText);
                if (expectedSha is null)
                    return new UpdaterResponse { Ok = false, Message = "El archivo SHA-256 oficial no es válido." };
            }

            tempRoot = Path.Combine(Path.GetTempPath(), "DonKeyHub", Guid.NewGuid().ToString("N"));
            Directory.CreateDirectory(tempRoot);

            var zipPath = Path.Combine(tempRoot, "plugin.zip");
            logger.LogInformation("Downloading {Plugin} ({Version})...", plugin.Name, plugin.LatestVersion);
            await DownloadFileWithPolicyAsync(http, plugin.Windows.Vst3ZipUrl, zipPath, ct);

            var actualSha = await SecurityPolicy.ComputeFileSha256Async(zipPath, ct);
            if (!actualSha.Equals(expectedSha, StringComparison.OrdinalIgnoreCase))
                return new UpdaterResponse { Ok = false, Message = "Verificación SHA-256 fallida. Instalación cancelada." };

            var extractDir = Path.Combine(tempRoot, "extracted");
            Directory.CreateDirectory(extractDir);
            ExtractZipSafely(zipPath, extractDir);

            var sourceBundle = Directory
                .GetDirectories(extractDir, plugin.Vst3BundleName, SearchOption.AllDirectories)
                .FirstOrDefault();

            if (sourceBundle is null)
                return new UpdaterResponse { Ok = false, Message = $"El archivo descargado no contiene '{plugin.Vst3BundleName}'." };

            Directory.CreateDirectory(HubConstants.Vst3CommonDir);
            var targetBundle = Path.Combine(HubConstants.Vst3CommonDir, plugin.Vst3BundleName);
            if (!SecurityPolicy.IsPathInsideDirectory(targetBundle, HubConstants.Vst3CommonDir))
                return new UpdaterResponse { Ok = false, Message = "Ruta destino fuera de la carpeta VST3." };

            var backupBundle = targetBundle + ".donkey-backup";
            if (Directory.Exists(backupBundle))
                Directory.Delete(backupBundle, recursive: true);

            if (Directory.Exists(targetBundle))
                Directory.Move(targetBundle, backupBundle);

            try
            {
                CopyDirectory(sourceBundle, targetBundle);
                if (Directory.Exists(backupBundle))
                    Directory.Delete(backupBundle, recursive: true);
            }
            catch
            {
                if (Directory.Exists(targetBundle))
                    Directory.Delete(targetBundle, recursive: true);
                if (Directory.Exists(backupBundle))
                    Directory.Move(backupBundle, targetBundle);
                throw;
            }

            var installed = LoadInstalled();
            installed[plugin.Id] = new InstalledPluginRecord
            {
                Id = plugin.Id,
                Version = plugin.LatestVersion,
                Vst3BundleName = plugin.Vst3BundleName,
                InstalledAtUtc = DateTime.UtcNow.ToString("O")
            };
            SaveInstalled(installed);

            logger.LogInformation("Installed {Plugin} {Version} to {Target}", plugin.Name, plugin.LatestVersion, targetBundle);
            return new UpdaterResponse
            {
                Ok = true,
                Message = $"{plugin.Name} {plugin.LatestVersion} instalado correctamente.",
                Installed = installed
            };
        }
        catch (IOException ex)
        {
            logger.LogError(ex, "I/O error installing {PluginId}", pluginId);
            return new UpdaterResponse
            {
                Ok = false,
                Message = "No se pudo reemplazar el plugin (¿está abierto en tu DAW?). Ciérralo e intenta de nuevo."
            };
        }
        catch (Exception ex)
        {
            logger.LogError(ex, "Error installing {PluginId}", pluginId);
            return new UpdaterResponse { Ok = false, Message = ex.Message };
        }
        finally
        {
            if (tempRoot is not null && Directory.Exists(tempRoot))
            {
                try { Directory.Delete(tempRoot, recursive: true); } catch { /* best effort */ }
            }
            _operationLock.Release();
        }
    }

    public async Task<UpdaterResponse> UninstallAsync(string pluginId, CancellationToken ct)
    {
        if (string.IsNullOrWhiteSpace(pluginId))
            return new UpdaterResponse { Ok = false, Message = "Falta pluginId." };

        await _operationLock.WaitAsync(ct);
        try
        {
            var installed = LoadInstalled();
            string? bundleName = installed.TryGetValue(pluginId, out var record) ? record.Vst3BundleName : null;

            if (bundleName is null)
            {
                using var http = CreateSafeHttpClient();
                var manifestJson = await DownloadStringWithPolicyAsync(http, HubConstants.ManifestUrl, ct);
                var manifest = JsonSerializer.Deserialize<PluginManifest>(manifestJson, PluginManifest.JsonOptions);
                bundleName = manifest?.Plugins
                    .FirstOrDefault(p => p.Id.Equals(pluginId, StringComparison.OrdinalIgnoreCase))
                    ?.Vst3BundleName;
            }

            if (string.IsNullOrWhiteSpace(bundleName))
                return new UpdaterResponse { Ok = false, Message = $"Plugin '{pluginId}' no encontrado." };

            if (!SecurityPolicy.IsSafeVst3BundleName(bundleName))
                return new UpdaterResponse { Ok = false, Message = "Nombre de bundle VST3 no permitido." };

            var targetBundle = Path.Combine(HubConstants.Vst3CommonDir, bundleName);
            if (!SecurityPolicy.IsPathInsideDirectory(targetBundle, HubConstants.Vst3CommonDir))
                return new UpdaterResponse { Ok = false, Message = "Ruta destino inválida." };

            if (Directory.Exists(targetBundle))
                Directory.Delete(targetBundle, recursive: true);

            installed.Remove(pluginId);
            SaveInstalled(installed);

            return new UpdaterResponse
            {
                Ok = true,
                Message = $"{bundleName} desinstalado.",
                Installed = installed
            };
        }
        catch (IOException ex)
        {
            logger.LogError(ex, "I/O error uninstalling {PluginId}", pluginId);
            return new UpdaterResponse
            {
                Ok = false,
                Message = "No se pudo desinstalar el plugin (¿está abierto en tu DAW?)."
            };
        }
        finally
        {
            _operationLock.Release();
        }
    }

    public async Task<UpdaterResponse> InstallSamplesAsync(string pluginId, CancellationToken ct)
    {
        if (string.IsNullOrWhiteSpace(pluginId))
            return new UpdaterResponse { Ok = false, Message = "Falta pluginId." };

        await _operationLock.WaitAsync(ct);
        string? tempRoot = null;
        try
        {
            using var metaHttp = CreateSafeHttpClient();
            var manifestJson = await DownloadStringWithPolicyAsync(metaHttp, HubConstants.ManifestUrl, ct);
            var manifest = JsonSerializer.Deserialize<PluginManifest>(manifestJson, PluginManifest.JsonOptions);
            var plugin = manifest?.Plugins.FirstOrDefault(p => p.Id.Equals(pluginId, StringComparison.OrdinalIgnoreCase));
            if (plugin is null)
                return new UpdaterResponse { Ok = false, Message = $"Plugin '{pluginId}' no encontrado en el manifiesto." };
            if (plugin.SamplePacks.Count == 0)
                return new UpdaterResponse { Ok = false, Message = $"{plugin.Name} no tiene bancos de samples configurados." };

            Directory.CreateDirectory(HubConstants.PianoSamplesDir);
            var installedIds = SamplePackSupport.LoadInstalledSampleIds();

            using var sampleHttp = CreateSafeHttpClient();
            sampleHttp.Timeout = TimeSpan.FromMinutes(60);

            var downloadedCount = 0;
            var skippedCount = 0;

            foreach (var pack in plugin.SamplePacks)
            {
                if (SamplePackSupport.IsSamplePackInstalledOnDisk(pack, HubConstants.PianoSamplesDir))
                {
                    installedIds.Add(pack.Id);
                    skippedCount++;
                    continue;
                }

                if (!SecurityPolicy.IsAllowedSampleUrl(pack.Url))
                    return new UpdaterResponse { Ok = false, Message = $"URL de samples rechazada por política de seguridad: {pack.Name}" };
                if (!SecurityPolicy.IsSafeRelativeSubdir(pack.TargetSubdir))
                    return new UpdaterResponse { Ok = false, Message = $"Carpeta destino inválida para {pack.Name}." };

                tempRoot = Path.Combine(Path.GetTempPath(), "DonKeyHubSamples", Guid.NewGuid().ToString("N"));
                Directory.CreateDirectory(tempRoot);

                var fileName = Path.GetFileName(new Uri(pack.Url).AbsolutePath);
                if (string.IsNullOrWhiteSpace(fileName))
                    fileName = $"{pack.Id}.zip";
                var archivePath = Path.Combine(tempRoot, fileName);

                logger.LogInformation("Downloading sample pack {Pack} ({Size} MB)...", pack.Name, pack.SizeMb);
                await DownloadSampleFileWithPolicyAsync(sampleHttp, pack.Url, archivePath, ct);

                var expectedSha256 = SecurityPolicy.ExtractSha256FromText(pack.Sha256);
                if (expectedSha256 is not null)
                {
                    var actual = await SecurityPolicy.ComputeFileSha256Async(archivePath, ct);
                    if (!actual.Equals(expectedSha256, StringComparison.OrdinalIgnoreCase))
                        return new UpdaterResponse { Ok = false, Message = $"Verificación SHA-256 fallida para {pack.Name}." };
                }
                else
                {
                    var expectedSha1 = SecurityPolicy.ExtractSha1FromText(pack.Sha1);
                    if (expectedSha1 is not null)
                    {
                        var actual = await SecurityPolicy.ComputeFileSha1Async(archivePath, ct);
                        if (!actual.Equals(expectedSha1, StringComparison.OrdinalIgnoreCase))
                            return new UpdaterResponse { Ok = false, Message = $"Verificación SHA-1 fallida para {pack.Name}." };
                    }
                }

                var targetDir = string.IsNullOrEmpty(pack.TargetSubdir)
                    ? HubConstants.PianoSamplesDir
                    : Path.Combine(HubConstants.PianoSamplesDir, pack.TargetSubdir.Replace('/', Path.DirectorySeparatorChar));

                if (!string.IsNullOrEmpty(pack.TargetSubdir) &&
                    !SecurityPolicy.IsPathInsideDirectory(targetDir, HubConstants.PianoSamplesDir))
                    return new UpdaterResponse { Ok = false, Message = $"Ruta destino inválida para {pack.Name}." };

                logger.LogInformation("Extracting sample pack {Pack} into {Target}...", pack.Name, targetDir);
                SamplePackSupport.ExtractArchiveSafely(archivePath, targetDir);

                if (pack.GenerateSfz.Equals("bitklavier", StringComparison.OrdinalIgnoreCase))
                {
                    var sfzOut = Path.Combine(targetDir, "bitKlavierGrand.sfz");
                    var regions = BitKlavierSfzGenerator.Generate(targetDir, sfzOut);
                    logger.LogInformation("Generated {Sfz} ({Regions} regions).", sfzOut, regions);
                }

                installedIds.Add(pack.Id);
                SamplePackSupport.SaveInstalledSampleIds(installedIds);
                downloadedCount++;

                try { Directory.Delete(tempRoot, recursive: true); } catch { /* best effort */ }
                tempRoot = null;
            }

            SamplePackSupport.SaveInstalledSampleIds(installedIds);
            var detected = SamplePackSupport.DetectInstalledSamplePackIds(manifest);
            var msg = downloadedCount > 0
                ? $"Samples de {plugin.Name} listos ({downloadedCount} descargados, {skippedCount} ya instalados) en {HubConstants.PianoSamplesDir}."
                : $"Todos los samples de {plugin.Name} ya estaban instalados en {HubConstants.PianoSamplesDir}.";

            return new UpdaterResponse
            {
                Ok = true,
                Message = msg,
                Installed = LoadInstalled(),
                InstalledSamplePackIds = detected
            };
        }
        catch (Exception ex)
        {
            logger.LogError(ex, "Error installing samples for {PluginId}", pluginId);
            return new UpdaterResponse { Ok = false, Message = $"Error descargando samples: {ex.Message}" };
        }
        finally
        {
            if (tempRoot is not null && Directory.Exists(tempRoot))
            {
                try { Directory.Delete(tempRoot, recursive: true); } catch { /* best effort */ }
            }
            _operationLock.Release();
        }
    }

    private static async Task<HttpResponseMessage> SendSampleWithSafeRedirectsAsync(HttpClient http, string url, CancellationToken ct)
    {
        if (!SecurityPolicy.IsAllowedSampleUrl(url))
            throw new InvalidOperationException("URL de samples no permitida.");

        var current = new Uri(url);
        for (var i = 0; i < 8; i++)
        {
            var response = await http.GetAsync(current, HttpCompletionOption.ResponseHeadersRead, ct);
            if ((int)response.StatusCode is >= 300 and < 400 && response.Headers.Location is { } location)
            {
                var next = location.IsAbsoluteUri ? location : new Uri(current, location);
                response.Dispose();
                if (!SecurityPolicy.IsAllowedSampleRedirectHost(next))
                    throw new InvalidOperationException($"Redirección de samples no permitida hacia {next.Host}.");
                current = next;
                continue;
            }
            response.EnsureSuccessStatusCode();
            return response;
        }
        throw new InvalidOperationException("Demasiadas redirecciones al descargar samples.");
    }

    private static async Task DownloadSampleFileWithPolicyAsync(HttpClient http, string url, string destinationPath, CancellationToken ct)
    {
        using var response = await SendSampleWithSafeRedirectsAsync(http, url, ct);
        await using var source = await response.Content.ReadAsStreamAsync(ct);
        await using var dest = File.Create(destinationPath);
        await source.CopyToAsync(dest, ct);
    }

    private static async Task<HttpResponseMessage> SendWithSafeRedirectsAsync(HttpClient http, string url, CancellationToken ct)
    {
        if (!SecurityPolicy.IsAllowedDownloadUrl(url))
            throw new InvalidOperationException("URL inicial no permitida.");

        var current = new Uri(url);
        for (var i = 0; i < 6; i++)
        {
            var response = await http.GetAsync(current, HttpCompletionOption.ResponseHeadersRead, ct);
            if ((int)response.StatusCode is >= 300 and < 400 && response.Headers.Location is { } location)
            {
                var next = location.IsAbsoluteUri ? location : new Uri(current, location);
                response.Dispose();
                if (!SecurityPolicy.IsAllowedRedirectHost(next))
                    throw new InvalidOperationException($"Redirección no permitida hacia {next.Host}.");
                current = next;
                continue;
            }
            response.EnsureSuccessStatusCode();
            return response;
        }
        throw new InvalidOperationException("Demasiadas redirecciones al descargar.");
    }

    private static async Task<string> DownloadStringWithPolicyAsync(HttpClient http, string url, CancellationToken ct)
    {
        using var response = await SendWithSafeRedirectsAsync(http, url, ct);
        return await response.Content.ReadAsStringAsync(ct);
    }

    private static async Task DownloadFileWithPolicyAsync(HttpClient http, string url, string destinationPath, CancellationToken ct)
    {
        using var response = await SendWithSafeRedirectsAsync(http, url, ct);
        await using var source = await response.Content.ReadAsStreamAsync(ct);
        await using var dest = File.Create(destinationPath);
        await source.CopyToAsync(dest, ct);
    }

    private static void ExtractZipSafely(string zipPath, string destinationDir)
    {
        using var archive = ZipFile.OpenRead(zipPath);
        foreach (var entry in archive.Entries)
        {
            var targetPath = Path.Combine(destinationDir, entry.FullName);
            if (!SecurityPolicy.IsPathInsideDirectory(targetPath, destinationDir))
                throw new InvalidOperationException("El archivo ZIP contiene una ruta insegura.");

            if (string.IsNullOrEmpty(entry.Name))
            {
                Directory.CreateDirectory(targetPath);
                continue;
            }

            var parent = Path.GetDirectoryName(targetPath);
            if (!string.IsNullOrEmpty(parent))
                Directory.CreateDirectory(parent);

            entry.ExtractToFile(targetPath, overwrite: true);
        }
    }

    private static void CopyDirectory(string sourceDir, string destinationDir)
    {
        Directory.CreateDirectory(destinationDir);
        foreach (var file in Directory.GetFiles(sourceDir))
        {
            var destFile = Path.Combine(destinationDir, Path.GetFileName(file));
            File.Copy(file, destFile, overwrite: true);
        }
        foreach (var dir in Directory.GetDirectories(sourceDir))
        {
            var destSubDir = Path.Combine(destinationDir, Path.GetFileName(dir));
            CopyDirectory(dir, destSubDir);
        }
    }
}
