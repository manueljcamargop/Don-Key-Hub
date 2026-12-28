using DonKeyHub.Core;
using DonKeyUpdaterService;

var builder = Host.CreateApplicationBuilder(args);

builder.Services.AddWindowsService(options =>
{
    options.ServiceName = HubConstants.ServiceName;
});

builder.Services.AddSingleton<PluginInstaller>();
builder.Services.AddHostedService<UpdaterPipeWorker>();

var host = builder.Build();
host.Run();
