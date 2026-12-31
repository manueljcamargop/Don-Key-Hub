using System.IO.Pipes;
using System.Security.AccessControl;
using System.Security.Principal;
using System.Text;
using System.Text.Json;
using DonKeyHub.Core;

namespace DonKeyUpdaterService;

public sealed class UpdaterPipeWorker(PluginInstaller installer, ILogger<UpdaterPipeWorker> logger) : BackgroundService
{
    protected override async Task ExecuteAsync(CancellationToken stoppingToken)
    {
        logger.LogInformation("DonKeyUpdaterService listening on pipe {PipeName}", HubConstants.PipeName);

        while (!stoppingToken.IsCancellationRequested)
        {
            try
            {
                await using var server = CreateSecurePipeServer();
                await server.WaitForConnectionAsync(stoppingToken);
                await HandleClientAsync(server, stoppingToken);
            }
            catch (OperationCanceledException) when (stoppingToken.IsCancellationRequested)
            {
                break;
            }
            catch (Exception ex)
            {
                logger.LogError(ex, "Pipe server error.");
                await Task.Delay(500, stoppingToken);
            }
        }
    }

    private static NamedPipeServerStream CreateSecurePipeServer()
    {
        var security = new PipeSecurity();
        security.AddAccessRule(new PipeAccessRule(
            new SecurityIdentifier(WellKnownSidType.LocalSystemSid, null),
            PipeAccessRights.FullControl,
            AccessControlType.Allow));
        security.AddAccessRule(new PipeAccessRule(
            new SecurityIdentifier(WellKnownSidType.BuiltinAdministratorsSid, null),
            PipeAccessRights.FullControl,
            AccessControlType.Allow));
        security.AddAccessRule(new PipeAccessRule(
            new SecurityIdentifier(WellKnownSidType.BuiltinUsersSid, null),
            PipeAccessRights.ReadWrite,
            AccessControlType.Allow));

        return NamedPipeServerStreamAcl.Create(
            HubConstants.PipeName,
            PipeDirection.InOut,
            maxNumberOfServerInstances: 4,
            PipeTransmissionMode.Byte,
            PipeOptions.Asynchronous,
            inBufferSize: 4096,
            outBufferSize: 4096,
            security);
    }

    private async Task HandleClientAsync(NamedPipeServerStream server, CancellationToken ct)
    {
        using var reader = new StreamReader(server, Encoding.UTF8, detectEncodingFromByteOrderMarks: false, bufferSize: 4096, leaveOpen: true);
        await using var writer = new StreamWriter(server, new UTF8Encoding(false), bufferSize: 4096, leaveOpen: true)
        {
            AutoFlush = true
        };

        var line = await reader.ReadLineAsync(ct);
        UpdaterResponse response;

        if (string.IsNullOrWhiteSpace(line))
        {
            response = new UpdaterResponse { Ok = false, Message = "Solicitud vacía." };
        }
        else
        {
            UpdaterRequest? request = null;
            try
            {
                request = JsonSerializer.Deserialize<UpdaterRequest>(line, PluginManifest.CompactJsonOptions);
            }
            catch (JsonException)
            {
                request = null;
            }

            response = request is null
                ? new UpdaterResponse { Ok = false, Message = "JSON inválido." }
                : request.Command switch
                {
                    UpdaterCommand.Ping => new UpdaterResponse { Ok = true, Message = "pong" },
                    UpdaterCommand.Status => await HandleStatusAsync(ct),
                    UpdaterCommand.InstallOrUpdate => await installer.InstallOrUpdateAsync(request.PluginId ?? string.Empty, ct),
                    UpdaterCommand.Uninstall => await installer.UninstallAsync(request.PluginId ?? string.Empty, ct),
                    UpdaterCommand.InstallSamples => await installer.InstallSamplesAsync(request.PluginId ?? string.Empty, ct),
                    _ => new UpdaterResponse { Ok = false, Message = "Comando no soportado." }
                };
        }

        var json = JsonSerializer.Serialize(response, PluginManifest.CompactJsonOptions);
        await writer.WriteLineAsync(json);
    }

    private async Task<UpdaterResponse> HandleStatusAsync(CancellationToken ct)
    {
        var (installed, sampleIds) = await installer.GetStatusAsync(ct);
        return new UpdaterResponse
        {
            Ok = true,
            Message = "ok",
            Installed = installed,
            InstalledSamplePackIds = sampleIds
        };
    }
}
