// Portable PE header check for whether an executable uses the Windows GUI subsystem.
using System.Buffers.Binary;
using System.IO;

internal static class ExecutableSubsystem
{
    private const ushort DosSignature = 0x5A4D; // "MZ"
    private const uint PeSignature = 0x00004550; // "PE\0\0"
    private const ushort Pe32Magic = 0x010B;
    private const ushort Pe32PlusMagic = 0x020B;
    private const ushort WindowsGuiSubsystem = 2; // IMAGE_SUBSYSTEM_WINDOWS_GUI
    private const int DosHeaderSize = 64;
    private const int PeOffsetField = 60;
    private const int CoffHeaderSize = 20;
    private const int SizeOfOptionalHeaderField = 4 + 16;
    private const int OptionalHeaderOffset = 4 + CoffHeaderSize;
    private const int SubsystemField = 68;
    private const int MinOptionalHeaderSize = SubsystemField + 2;

    /// Whether the file is a Windows GUI executable (IMAGE_SUBSYSTEM_WINDOWS_GUI). Console tools
    /// (IMAGE_SUBSYSTEM_WINDOWS_CUI, such as powercfg.exe) do not hand off to Store GUI apps.
    public static bool IsGuiExecutable(string path)
    {
        try
        {
            using var stream = new FileStream(
                path,
                FileMode.Open,
                FileAccess.Read,
                FileShare.ReadWrite | FileShare.Delete);
            return IsGuiExecutable(stream);
        }
        catch (Exception error) when (error is IOException or UnauthorizedAccessException or ArgumentException or NotSupportedException)
        {
            return false;
        }
    }

    public static bool IsGuiExecutable(Stream stream)
    {
        if (!stream.CanRead || !stream.CanSeek) return false;
        stream.Seek(0, SeekOrigin.Begin);
        Span<byte> dos = stackalloc byte[DosHeaderSize];
        if (stream.ReadAtLeast(dos, dos.Length, throwOnEndOfStream: false) < dos.Length) return false;
        if (BinaryPrimitives.ReadUInt16LittleEndian(dos) != DosSignature) return false;

        var peOffset = BinaryPrimitives.ReadInt32LittleEndian(dos[PeOffsetField..]);
        if (peOffset < 0 || (long)peOffset + OptionalHeaderOffset + MinOptionalHeaderSize > stream.Length)
            return false;

        stream.Seek(peOffset, SeekOrigin.Begin);
        Span<byte> pe = stackalloc byte[OptionalHeaderOffset + MinOptionalHeaderSize];
        if (stream.ReadAtLeast(pe, pe.Length, throwOnEndOfStream: false) < pe.Length) return false;
        if (BinaryPrimitives.ReadUInt32LittleEndian(pe) != PeSignature) return false;

        var optionalHeaderSize = BinaryPrimitives.ReadUInt16LittleEndian(pe[SizeOfOptionalHeaderField..]);
        if (optionalHeaderSize < MinOptionalHeaderSize
            || (long)peOffset + OptionalHeaderOffset + optionalHeaderSize > stream.Length)
            return false;

        var optional = pe[OptionalHeaderOffset..];
        var magic = BinaryPrimitives.ReadUInt16LittleEndian(optional);
        if (magic != Pe32Magic && magic != Pe32PlusMagic) return false;

        return BinaryPrimitives.ReadUInt16LittleEndian(optional[SubsystemField..]) == WindowsGuiSubsystem;
    }
}
