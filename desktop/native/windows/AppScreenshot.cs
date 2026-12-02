// `app-screenshot` on Windows: one app's window, even behind others, drawn into the 1280×800 canvas app-* coordinates are in.
using System.Drawing;
using System.Drawing.Imaging;
using System.Text.Json.Nodes;

internal static class AppScreenshot
{
    /// Windows asks no Screen Recording permission, so `screen_recording_denied` never comes back;
    /// a window PrintWindow won't draw is `capture_failed`.
    public static JsonObject Take(int pid, long? windowId)
    {
        AppTarget.App(pid);
        var window = AppWindow.Resolve(pid, windowId);
        var jpeg = Canvas(window) ?? throw new Refusal("capture_failed");
        return new JsonObject
        {
            ["ok"] = true,
            ["image"] = new JsonObject { ["media_type"] = "image/jpeg", ["data"] = jpeg },
            ["width"] = AppWindow.CanvasWidth,
            ["height"] = AppWindow.CanvasHeight,
            ["window"] = window.Described(),
            ["scale"] = window.Scale,
        };
    }

    /// The window at the canvas's top-left at its scale, the rest black.
    private static string? Canvas(AppWindow window)
    {
        try
        {
            using var drawn = WindowPicture.Draw(window.Handle, window.Frame);
            if (drawn is null) return null;
            var size = new Size(
                Math.Max(1, (int)Math.Round(window.Width * window.Scale)),
                Math.Max(1, (int)Math.Round(window.Height * window.Scale)));
            using var canvas = new Bitmap(AppWindow.CanvasWidth, AppWindow.CanvasHeight, PixelFormat.Format24bppRgb);
            using (var graphics = Graphics.FromImage(canvas))
            {
                graphics.Clear(Color.Black);
                graphics.DrawImage(drawn, new Rectangle(Point.Empty, size), new Rectangle(0, 0, drawn.Width, drawn.Height), GraphicsUnit.Pixel);
            }
            return WindowPicture.Jpeg(canvas);
        }
        catch { return null; } // GDI+ reports a failed draw as any of several exceptions
    }
}
