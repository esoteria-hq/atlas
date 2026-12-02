// One window's own picture (PrintWindow with full content, so whatever covers it, the capsule
// included, is never in it), cropped to its frame, and JPEG encoding: shared by `capture` and
// `app-screenshot`.
using System.Drawing;
using System.Drawing.Imaging;

internal static class WindowPicture
{
    /// The window drawn by itself, cropped to `frame` (screen pixels); null when Windows won't draw it.
    public static Bitmap? Draw(IntPtr window, Win32.RECT frame)
    {
        if (!Win32.GetWindowRect(window, out var whole)) return null;
        int width = whole.Right - whole.Left, height = whole.Bottom - whole.Top;
        if (width <= 0 || height <= 0) return null;
        using var drawn = new Bitmap(width, height, PixelFormat.Format32bppArgb);
        using (var canvas = Graphics.FromImage(drawn))
        {
            var hdc = canvas.GetHdc();
            var ok = Win32.PrintWindow(window, hdc, Win32.PW_RENDERFULLCONTENT);
            canvas.ReleaseHdc(hdc);
            if (!ok) return null;
        }
        var crop = Rectangle.Intersect(
            new Rectangle(frame.Left - whole.Left, frame.Top - whole.Top, frame.Right - frame.Left, frame.Bottom - frame.Top),
            new Rectangle(0, 0, width, height));
        return crop.Width > 0 && crop.Height > 0 ? drawn.Clone(crop, PixelFormat.Format32bppArgb) : null;
    }

    /// The picture as base64 JPEG, quality 80.
    public static string Jpeg(Bitmap picture)
    {
        var jpeg = ImageCodecInfo.GetImageEncoders().First(codec => codec.MimeType == "image/jpeg");
        using var quality = new EncoderParameters(1);
        quality.Param[0] = new EncoderParameter(System.Drawing.Imaging.Encoder.Quality, 80L);
        using var bytes = new System.IO.MemoryStream();
        picture.Save(bytes, jpeg, quality);
        return Convert.ToBase64String(bytes.ToArray());
    }
}
