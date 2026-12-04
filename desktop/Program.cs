using System;
using System.Windows.Forms;

namespace KinSysDesktop;

internal static class Program
{
    [STAThread]
    private static void Main()
    {
        ApplicationConfiguration.Initialize();
        Application.SetUnhandledExceptionMode(UnhandledExceptionMode.CatchException);
        Application.ThreadException += (_, e) =>
            MessageBox.Show(e.Exception.Message, "KIN-SYS", MessageBoxButtons.OK, MessageBoxIcon.Error);
        Application.Run(new KinSysWindow());
    }
}
