using System.Formats.Tar;
using System.IO.Compression;
using System.Text.Json;
using DonKeyHub.Core;
using SharpCompress.Archives;
using SharpCompress.Archives.SevenZip;
using SharpCompress.Common;

namespace DonKeyUpdaterService;

public static class SamplePackSupport
{
    public static HashSet<string> LoadInstalledSampleIds()
    {
        try
        {
            if (!File.Exists(HubConstants.InstalledSamplesDbPath))
                return new(StringComparer.OrdinalIgnoreCase);
            var json = File.ReadAllText(HubConstants.InstalledSamplesDbPath);
            var list = JsonSerializer.Deserialize<List<string>>(json, PluginManifest.JsonOptions);
            return list is null
                ? new(StringComparer.OrdinalIgnoreCase)
                : new(list, StringComparer.OrdinalIgnoreCase);
        }
        catch
        {
            return new(StringComparer.OrdinalIgnoreCase);
        }
    }

    public static void SaveInstalledSampleIds(HashSet<string> ids)
    {
        Directory.CreateDirectory(HubConstants.ProgramDataDir);
        var json = JsonSerializer.Serialize(ids.Order().ToList(), PluginManifest.JsonOptions);
        var tmp = HubConstants.InstalledSamplesDbPath + ".tmp";
        File.WriteAllText(tmp, json);
        File.Move(tmp, HubConstants.InstalledSamplesDbPath, overwrite: true);
    }

    public static bool IsSamplePackInstalledOnDisk(SamplePackEntry pack, string rootDir)
    {
        if (!Directory.Exists(rootDir))
            return false;

        if (!string.IsNullOrWhiteSpace(pack.DetectPath) && SecurityPolicy.IsSafeRelativeSubdir(pack.DetectPath))
        {
            var p = Path.Combine(rootDir, pack.DetectPath.Replace('/', Path.DirectorySeparatorChar));
            if (SecurityPolicy.IsPathInsideDirectory(p, rootDir) && (File.Exists(p) || Directory.Exists(p)))
                return true;
        }

        if (!string.IsNullOrWhiteSpace(pack.DetectPattern) &&
            !pack.DetectPattern.Contains("..", StringComparison.Ordinal) &&
            pack.DetectPattern.IndexOfAny(['/', '\\', ':']) < 0)
        {
            var dirs = Directory.GetDirectories(rootDir, pack.DetectPattern, SearchOption.TopDirectoryOnly);
            if (dirs.Any(d => Directory.EnumerateFiles(d, "*.sfz", SearchOption.AllDirectories).Any()))
                return true;
        }

        return false;
    }

    public static List<string> DetectInstalledSamplePackIds(PluginManifest? manifest)
    {
        var ids = LoadInstalledSampleIds();
        if (manifest is null)
            return ids.Order().ToList();

        var detected = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
        foreach (var plugin in manifest.Plugins)
        {
            foreach (var pack in plugin.SamplePacks)
            {
                if (IsSamplePackInstalledOnDisk(pack, HubConstants.PianoSamplesDir))
                    detected.Add(pack.Id);
            }
        }
        return detected.Order().ToList();
    }

    public static void ExtractArchiveSafely(string archivePath, string destinationDir)
    {
        Directory.CreateDirectory(destinationDir);
        var lower = archivePath.ToLowerInvariant();

        if (lower.EndsWith(".zip", StringComparison.Ordinal))
        {
            using var archive = ZipFile.OpenRead(archivePath);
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
        else if (lower.EndsWith(".tar.gz", StringComparison.Ordinal) || lower.EndsWith(".tgz", StringComparison.Ordinal))
        {
            using var fileStream = File.OpenRead(archivePath);
            using var gzipStream = new GZipStream(fileStream, CompressionMode.Decompress);
            using var reader = new TarReader(gzipStream);

            while (reader.GetNextEntry() is { } entry)
            {
                if (entry.Name is "." or "./")
                    continue;
                var targetPath = Path.Combine(destinationDir, entry.Name.Replace('/', Path.DirectorySeparatorChar));
                if (!SecurityPolicy.IsPathInsideDirectory(targetPath, destinationDir))
                    throw new InvalidOperationException("El archivo tar.gz contiene una ruta insegura.");

                if (entry.EntryType == TarEntryType.Directory)
                {
                    Directory.CreateDirectory(targetPath);
                    continue;
                }
                if (entry.EntryType is not (TarEntryType.RegularFile or TarEntryType.V7RegularFile))
                    continue;

                var parent = Path.GetDirectoryName(targetPath);
                if (!string.IsNullOrEmpty(parent))
                    Directory.CreateDirectory(parent);

                entry.ExtractToFile(targetPath, overwrite: true);
            }
        }
        else if (lower.EndsWith(".7z", StringComparison.Ordinal))
        {
            using var archive = SevenZipArchive.OpenArchive(archivePath);
            foreach (var entry in archive.Entries)
            {
                if (entry.IsDirectory || string.IsNullOrEmpty(entry.Key))
                    continue;

                var targetPath = Path.Combine(destinationDir, entry.Key.Replace('/', Path.DirectorySeparatorChar));
                if (!SecurityPolicy.IsPathInsideDirectory(targetPath, destinationDir))
                    throw new InvalidOperationException("El archivo 7z contiene una ruta insegura.");

                var parent = Path.GetDirectoryName(targetPath);
                if (!string.IsNullOrEmpty(parent))
                    Directory.CreateDirectory(parent);

                entry.WriteToDirectory(destinationDir, new ExtractionOptions
                {
                    ExtractFullPath = true,
                    Overwrite = true
                });
            }
        }
        else
        {
            throw new InvalidOperationException($"Formato de archivo de samples no soportado: {Path.GetFileName(archivePath)}");
        }
    }
}
