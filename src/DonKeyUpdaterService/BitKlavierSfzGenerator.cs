using System.Text;
using System.Text.RegularExpressions;

namespace DonKeyUpdaterService;

/// <summary>
/// Generates bitKlavierGrand.sfz for The bitKlavier Grand (Steinway Model D, CC-BY 4.0)
/// matching scripts/generate_bitklavier_sfz.py in Don-Key-Piano.
/// </summary>
public static partial class BitKlavierSfzGenerator
{
    private static readonly Dictionary<string, int> NoteOffsets = new(StringComparer.OrdinalIgnoreCase)
    {
        ["C"] = 0, ["C#"] = 1, ["DB"] = 1,
        ["D"] = 2, ["D#"] = 3, ["EB"] = 3,
        ["E"] = 4,
        ["F"] = 5, ["F#"] = 6, ["GB"] = 6,
        ["G"] = 7, ["G#"] = 8, ["AB"] = 8,
        ["A"] = 9, ["A#"] = 10, ["BB"] = 10,
        ["B"] = 11
    };

    [GeneratedRegex(@"^([A-Ga-g][#b]?)(-?\d+)v(\d+)\.(wav|flac)$", RegexOptions.IgnoreCase)]
    private static partial Regex MainRegex();

    [GeneratedRegex(@"^harm([A-Ga-g][#b]?)(-?\d+)v(\d+)\.(wav|flac)$", RegexOptions.IgnoreCase)]
    private static partial Regex HarmRegex();

    [GeneratedRegex(@"^rel(\d+)\.(wav|flac)$", RegexOptions.IgnoreCase)]
    private static partial Regex RelRegex();

    [GeneratedRegex(@"^pedal([DUdu])(\d+)\.(wav|flac)$", RegexOptions.IgnoreCase)]
    private static partial Regex PedalRegex();

    private static int? NoteToMidi(string name, string octaveStr)
    {
        if (!NoteOffsets.TryGetValue(name, out var offset))
            return null;
        if (!int.TryParse(octaveStr, out var octave))
            return null;
        var midi = (octave + 1) * 12 + offset;
        return midi is >= 0 and <= 127 ? midi : null;
    }

    private static List<(int Value, int Lo, int Hi)> SplitRanges(IEnumerable<int> values, int loBound, int hiBound)
    {
        var sorted = values.Distinct().Order().ToList();
        if (sorted.Count == 0) return [];
        if (sorted.Count == 1) return [(sorted[0], loBound, hiBound)];

        var result = new List<(int, int, int)>(sorted.Count);
        for (var i = 0; i < sorted.Count; i++)
        {
            var lo = i == 0 ? loBound : (sorted[i - 1] + sorted[i]) / 2 + 1;
            var hi = i == sorted.Count - 1 ? hiBound : (sorted[i] + sorted[i + 1]) / 2;
            result.Add((sorted[i], lo, hi));
        }
        return result;
    }

    private static List<(int Vel, int Lo, int Hi)> SplitVelocityLayers(IEnumerable<int> vels)
    {
        var sorted = vels.Distinct().Order().ToList();
        var n = sorted.Count;
        if (n == 0) return [];
        if (n == 1) return [(sorted[0], 1, 127)];

        var result = new List<(int, int, int)>(n);
        for (var i = 0; i < n; i++)
        {
            var lo = i == 0 ? 1 : (int)Math.Round(i * 127.0 / n) + 1;
            var hi = i == n - 1 ? 127 : (int)Math.Round((i + 1) * 127.0 / n);
            lo = Math.Clamp(lo, 1, hi);
            result.Add((sorted[i], lo, hi));
        }
        return result;
    }

    public static int Generate(string samplesRoot, string outputSfzPath)
    {
        var mainNotes = new Dictionary<int, Dictionary<int, string>>();
        var harmNotes = new Dictionary<int, Dictionary<int, string>>();
        var relNotes = new Dictionary<int, string>();
        var pedalDown = new Dictionary<int, string>();
        var pedalUp = new Dictionary<int, string>();

        var baseDir = Path.GetDirectoryName(Path.GetFullPath(outputSfzPath)) ?? samplesRoot;

        foreach (var filePath in Directory.EnumerateFiles(samplesRoot, "*.*", SearchOption.AllDirectories).Order(StringComparer.Ordinal))
        {
            var fname = Path.GetFileName(filePath);
            if (fname.StartsWith("._", StringComparison.Ordinal))
                continue;
            if (filePath.Contains($"{Path.DirectorySeparatorChar}__MACOSX{Path.DirectorySeparatorChar}", StringComparison.OrdinalIgnoreCase))
                continue;

            var relPath = Path.GetRelativePath(baseDir, Path.GetFullPath(filePath)).Replace('\\', '/');

            var hm = HarmRegex().Match(fname);
            if (hm.Success)
            {
                var midi = NoteToMidi(hm.Groups[1].Value, hm.Groups[2].Value);
                if (midi.HasValue && int.TryParse(hm.Groups[3].Value, out var vel))
                {
                    if (!harmNotes.TryGetValue(midi.Value, out var map))
                        harmNotes[midi.Value] = map = new Dictionary<int, string>();
                    map[vel] = relPath;
                }
                continue;
            }

            var mm = MainRegex().Match(fname);
            if (mm.Success)
            {
                var midi = NoteToMidi(mm.Groups[1].Value, mm.Groups[2].Value);
                if (midi.HasValue && int.TryParse(mm.Groups[3].Value, out var vel))
                {
                    if (!mainNotes.TryGetValue(midi.Value, out var map))
                        mainNotes[midi.Value] = map = new Dictionary<int, string>();
                    map[vel] = relPath;
                }
                continue;
            }

            var rm = RelRegex().Match(fname);
            if (rm.Success && int.TryParse(rm.Groups[1].Value, out var keyNum) && keyNum is >= 1 and <= 88)
            {
                relNotes[20 + keyNum] = relPath;
                continue;
            }

            var pm = PedalRegex().Match(fname);
            if (pm.Success && int.TryParse(pm.Groups[2].Value, out var pVel))
            {
                if (pm.Groups[1].Value.Equals("D", StringComparison.OrdinalIgnoreCase))
                    pedalDown[pVel] = relPath;
                else
                    pedalUp[pVel] = relPath;
            }
        }

        if (mainNotes.Count == 0)
            throw new InvalidOperationException($"No se encontraron muestras válidas de bitKlavier Grand en '{samplesRoot}'.");

        var sb = new StringBuilder();
        sb.AppendLine("// Concert Grand D — The bitKlavier Grand (Steinway Model D)");
        sb.AppendLine("// Source: Dan Trueman / Princeton University (CC-BY 4.0)");
        sb.AppendLine("// Generated by Don-Key Hub");
        sb.AppendLine();
        sb.AppendLine("<global>");
        sb.AppendLine("ampeg_attack=0.001");
        sb.AppendLine("ampeg_release=0.45");
        sb.AppendLine("amp_veltrack=96");
        sb.AppendLine();
        sb.AppendLine("<group>");
        sb.AppendLine("loop_mode=no_loop");

        var count = 0;
        foreach (var (pitch, lokey, hikey) in SplitRanges(mainNotes.Keys, 21, 108))
        {
            var velMap = mainNotes[pitch];
            foreach (var (vel, lovel, hivel) in SplitVelocityLayers(velMap.Keys))
            {
                sb.AppendLine($"<region> lokey={lokey} hikey={hikey} pitch_keycenter={pitch} lovel={lovel} hivel={hivel} sample={velMap[vel]}");
                count++;
            }
        }

        if (harmNotes.Count > 0)
        {
            sb.AppendLine();
            sb.AppendLine("<group>");
            sb.AppendLine("trigger=release");
            sb.AppendLine("volume=-10");
            sb.AppendLine("ampeg_release=0.35");
            foreach (var (pitch, lokey, hikey) in SplitRanges(harmNotes.Keys, 21, 108))
            {
                var velMap = harmNotes[pitch];
                foreach (var (vel, lovel, hivel) in SplitVelocityLayers(velMap.Keys))
                {
                    sb.AppendLine($"<region> lokey={lokey} hikey={hikey} pitch_keycenter={pitch} lovel={lovel} hivel={hivel} sample={velMap[vel]}");
                    count++;
                }
            }
        }

        if (relNotes.Count > 0)
        {
            sb.AppendLine();
            sb.AppendLine("<group>");
            sb.AppendLine("trigger=release_key");
            sb.AppendLine("volume=-18");
            sb.AppendLine("loop_mode=one_shot");
            foreach (var midi in relNotes.Keys.Order())
            {
                sb.AppendLine($"<region> key={midi} sample={relNotes[midi]}");
                count++;
            }
        }

        if (pedalDown.Count > 0)
        {
            sb.AppendLine();
            sb.AppendLine("<group>");
            sb.AppendLine("lokey=-1 hikey=-1");
            sb.AppendLine("volume=-14");
            sb.AppendLine("loop_mode=one_shot");
            sb.AppendLine("on_locc64=64 on_hicc64=127");
            var first = pedalDown.OrderBy(kv => kv.Key).First();
            sb.AppendLine($"<region> sample={first.Value}");
            count++;
        }

        if (pedalUp.Count > 0)
        {
            sb.AppendLine();
            sb.AppendLine("<group>");
            sb.AppendLine("lokey=-1 hikey=-1");
            sb.AppendLine("volume=-16");
            sb.AppendLine("loop_mode=one_shot");
            sb.AppendLine("on_locc64=0 on_hicc64=63");
            var first = pedalUp.OrderBy(kv => kv.Key).First();
            sb.AppendLine($"<region> sample={first.Value}");
            count++;
        }

        var parent = Path.GetDirectoryName(outputSfzPath);
        if (!string.IsNullOrEmpty(parent))
            Directory.CreateDirectory(parent);
        File.WriteAllText(outputSfzPath, sb.ToString(), new UTF8Encoding(false));
        return count;
    }
}
