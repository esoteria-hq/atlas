// Available WASAPI microphones and ordered input selection for meeting capture.
using NAudio.CoreAudioApi;
using NAudio.Wave;
using System.Text.Json;
using System.Text.Json.Nodes;

internal static class AudioInputs
{
    public static string?[]? Parse(string text)
    {
        try
        {
            if (JsonNode.Parse(text) is not JsonArray items || items.Count > 16) return null;
            var names = new List<string?>();
            foreach (var item in items)
            {
                if (item is null) names.Add(null);
                else if (item is JsonValue v && v.TryGetValue<string>(out var name) && name.Length is > 0 and <= 500) names.Add(name);
                else return null;
            }
            return names.Count == 0 ? [null] : names.ToArray();
        }
        catch (JsonException) { return null; }
    }
    public static JsonObject Reply()
    {
        try
        {
            using var e = new MMDeviceEnumerator();
            string? current = null;
            try { using var device = e.GetDefaultAudioEndpoint(DataFlow.Capture, Role.Console); current = device.ID; } catch { }
            var rows = new JsonArray();
            foreach (var device in e.EnumerateAudioEndPoints(DataFlow.Capture, DeviceState.Active))
                using (device) rows.Add(new JsonObject { ["id"] = device.ID, ["name"] = device.FriendlyName, ["isDefault"] = device.ID == current });
            return new JsonObject { ["ok"] = true, ["devices"] = rows };
        }
        catch { return new JsonObject { ["ok"] = false, ["error"] = "audio_devices_unavailable" }; }
    }
    public static List<string> Candidates(string?[] order)
    {
        using var e = new MMDeviceEnumerator();
        var inputs = new List<(string Id, string Name)>();
        foreach (var device in e.EnumerateAudioEndPoints(DataFlow.Capture, DeviceState.Active))
            using (device) inputs.Add((device.ID, device.FriendlyName));
        var result = new List<string>();
        foreach (var name in order)
        {
            string? id = null;
            if (name is null) { try { using var d = e.GetDefaultAudioEndpoint(DataFlow.Capture, Role.Console); id = d.ID; } catch { } }
            else { var matches = inputs.Where(d => d.Name == name).ToList(); if (matches.Count == 1) id = matches[0].Id; }
            if (id is not null && !result.Contains(id)) result.Add(id);
        }
        return result;
    }
    public static InputCapture Open(string?[] order, Action<InputCapture> prepare)
    {
        using var e = new MMDeviceEnumerator();
        foreach (var id in Candidates(order))
        {
            MMDevice? device = null;
            InputCapture? capture = null;
            try {
                device = e.GetDevice(id); capture = new InputCapture(device);
                prepare(capture); capture.StartRecording(); return capture;
            }
            catch { if (capture is not null) capture.Dispose(); else device?.Dispose(); }
        }
        throw new InvalidOperationException("No preferred microphone is available.");
    }
}


internal sealed class InputCapture(MMDevice device) : IWaveIn
{
    private readonly WasapiCapture capture = new(device);
    public string Id => device.ID;
    public bool Stopped => capture.CaptureState == CaptureState.Stopped;
    public WaveFormat WaveFormat { get => capture.WaveFormat; set => capture.WaveFormat = value; }
    public event EventHandler<WaveInEventArgs>? DataAvailable { add => capture.DataAvailable += value; remove => capture.DataAvailable -= value; }
    public event EventHandler<StoppedEventArgs>? RecordingStopped { add => capture.RecordingStopped += value; remove => capture.RecordingStopped -= value; }
    public void StartRecording() => capture.StartRecording();
    public void StopRecording() => capture.StopRecording();
    public void Dispose() { capture.Dispose(); device.Dispose(); }
}
