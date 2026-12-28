using System.IO;
using System.IO.Pipes;
using System.Text;
using System.Text.Json;
using DonKeyHub.Core;

namespace DonKeyHub.App.Services;

public sealed class UpdaterClient
{
    public async Task<UpdaterResponse> SendAsync(UpdaterRequest request, int connectTimeoutMs = 2500, CancellationToken ct = default)
    {
        try
        {
            await using var client = new NamedPipeClientStream(
                ".",
                HubConstants.PipeName,
                PipeDirection.InOut,
                PipeOptions.Asynchronous);

            await client.ConnectAsync(connectTimeoutMs, ct);

            await using var writer = new StreamWriter(client, new UTF8Encoding(false), bufferSize: 4096, leaveOpen: true)
            {
                AutoFlush = true
            };
            using var reader = new StreamReader(client, Encoding.UTF8, detectEncodingFromByteOrderMarks: false, bufferSize: 4096, leaveOpen: true);

            var payload = JsonSerializer.Serialize(request, PluginManifest.CompactJsonOptions);
            await writer.WriteLineAsync(payload);

            var line = await reader.ReadLineAsync(ct);
            if (string.IsNullOrWhiteSpace(line))
                return new UpdaterResponse { Ok = false, Message = "Sin respuesta del servicio." };

            return JsonSerializer.Deserialize<UpdaterResponse>(line, PluginManifest.CompactJsonOptions)
                   ?? new UpdaterResponse { Ok = false, Message = "Respuesta inválida del servicio." };
        }
        catch (TimeoutException)
        {
            return new UpdaterResponse { Ok = false, Message = "El servicio DonKeyUpdaterService no está activo." };
        }
        catch (JsonException ex)
        {
            return new UpdaterResponse { Ok = false, Message = $"Respuesta JSON inválida del servicio: {ex.Message}" };
        }
        catch (IOException ex)
        {
            return new UpdaterResponse { Ok = false, Message = $"Error de comunicación con el servicio: {ex.Message}" };
        }
    }
}
