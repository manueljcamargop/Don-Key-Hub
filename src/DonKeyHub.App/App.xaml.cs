using System.Windows;
using System.Windows.Threading;

namespace DonKeyHub.App;

public partial class App : Application
{
    public App()
    {
        DispatcherUnhandledException += OnDispatcherUnhandledException;
    }

    private void OnDispatcherUnhandledException(object sender, DispatcherUnhandledExceptionEventArgs e)
    {
        MessageBox.Show(
            $"Error inesperado al iniciar Don-Key Hub:\n\n{e.Exception.Message}",
            "Don-Key Hub",
            MessageBoxButton.OK,
            MessageBoxImage.Error);
        e.Handled = true;
    }
}
