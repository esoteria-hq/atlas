// Windows meeting capture from old Atlas: WASAPI system audio and microphone, stereo AAC.
using System.Diagnostics;
using System.Runtime.InteropServices;
using NAudio.CoreAudioApi;
using NAudio.CoreAudioApi.Interfaces;
using NAudio.MediaFoundation;
using NAudio.Wave;
internal static class MicHolder
{
    public static string? Find()
    {
        using var enumerator = new MMDeviceEnumerator();
        var devices = new List<MMDevice>();
        foreach (var role in new[] { Role.Communications, Role.Console })
        {
            try { devices.Add(enumerator.GetDefaultAudioEndpoint(DataFlow.Capture, role)); } catch { }
        }
        try
        {
            foreach (var d in enumerator.EnumerateAudioEndPoints(DataFlow.Capture, DeviceState.Active)) devices.Add(d);
        }
        catch { }
        var self = (uint)Environment.ProcessId;
        var seen = new HashSet<string>();
        string? fallback = null;
        Dictionary<uint, (uint Parent, string Image)>? tree = null;
        foreach (var device in devices)
        {
            if (!seen.Add(device.ID)) continue;
            SessionCollection sessions;
            try { sessions = device.AudioSessionManager.Sessions; } catch { continue; }
            for (var i = 0; i < sessions.Count; i++)
            {
                var s = sessions[i];
                if (s.State != AudioSessionState.AudioSessionStateActive) continue;
                var pid = s.GetProcessID;
                if (pid == 0 || pid == self) continue;
                tree ??= ProcessTree.Snapshot();
                var image = OwningApp(pid, tree);
                if (image is null) continue;
                if (image.StartsWith("atlas")) { fallback ??= image; continue; }
                return image;
            }
        }
        return fallback;
    }
    private static string? OwningApp(uint pid, Dictionary<uint, (uint Parent, string Image)> tree)
    {
        if (!tree.TryGetValue(pid, out var node)) return null;
        var image = node.Image;
        for (var hops = 0; hops < 8 && image == "msedgewebview2.exe"; hops++)
        {
            if (!tree.TryGetValue(node.Parent, out var up)) break;
            node = up;
            image = up.Image;
        }
        return image;
    }
    public static int Watch()
    {
        var done = new ManualResetEventSlim(false);
        new Thread(() =>
        {
            try { while (Console.In.ReadLine() != null) { } } catch { }
            done.Set();
        }) { IsBackground = true }.Start();
        string? last = null;
        while (!done.IsSet)
        {
            string line;
            try
            {
                var zoom = Process.GetProcessesByName("CptHost").Length > 0 ? 1 : 0;
                line = $"{Find() ?? ""}\t{zoom}";
            }
            catch
            {
                line = "\t0";
            }
            if (line != last)
            {
                Console.Out.WriteLine(line);
                Console.Out.Flush();
                last = line;
            }
            done.Wait(1_000);
        }
        return 0;
    }
}
internal static class ProcessTree
{
    public static Dictionary<uint, (uint Parent, string Image)> Snapshot()
    {
        var map = new Dictionary<uint, (uint, string)>();
        var snap = Native.CreateToolhelp32Snapshot(Native.TH32CS_SNAPPROCESS, 0);
        if (snap == IntPtr.Zero || snap == new IntPtr(-1)) return map;
        try
        {
            var entry = new Native.PROCESSENTRY32W { dwSize = (uint)Marshal.SizeOf<Native.PROCESSENTRY32W>() };
            if (!Native.Process32FirstW(snap, ref entry)) return map;
            do
            {
                map[entry.th32ProcessID] = (entry.th32ParentProcessID, entry.szExeFile.ToLowerInvariant());
            } while (Native.Process32NextW(snap, ref entry));
        }
        finally
        {
            Native.CloseHandle(snap);
        }
        return map;
    }
}
