// Whether a screen reader runs: what `screen-reader` answers. Windows's screen reader flag says so
// for NVDA and JAWS, but Narrator leaves it off (seen with Narrator on, Windows 11, 2026-12-05),
// so a running Narrator counts too.
using System.Diagnostics;
using System.Runtime.InteropServices;

internal static class ScreenReader
{
    const uint SPI_GETSCREENREADER = 0x0046;

    [DllImport("user32.dll")]
    static extern bool SystemParametersInfo(uint action, uint param, ref int value, uint winIni);

    public static bool On()
    {
        var flag = 0;
        if (SystemParametersInfo(SPI_GETSCREENREADER, 0, ref flag, 0) && flag != 0) return true;
        var narrators = Process.GetProcessesByName("Narrator");
        foreach (var narrator in narrators) narrator.Dispose();
        return narrators.Length > 0;
    }
}
