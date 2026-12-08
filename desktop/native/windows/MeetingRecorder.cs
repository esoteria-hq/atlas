// Windows meeting capture from old Atlas: WASAPI system audio and microphone, stereo AAC.
using System.Diagnostics;
using System.Runtime.InteropServices;
using NAudio.CoreAudioApi;
using NAudio.CoreAudioApi.Interfaces;
using NAudio.MediaFoundation;
using NAudio.Wave;
internal static class Recorder
{
    private const int TargetRate = 48_000;
    private const int BitRate = 96_000;
    private const int WindowMs = 50;
    private const float AudibleRms = 0.004f; // ≈ -48 dBFS, the Mac helper's floor
    private const int MicSilentCheckMs = 60_000;
    private sealed class Leg
    {
        private static readonly Guid SubtypeIeeeFloat = new("00000003-0000-0010-8000-00aa00389b71");
        private WaveFormat _fmt;
        private readonly object _lock = new();
        private readonly List<float> _pending = new();
        private double _phase;
        private float _last;
        public Leg(WaveFormat fmt) { _fmt = fmt; }
        public void Reformat(WaveFormat fmt) { _fmt = fmt; _phase = 0; _last = 0; }
        private static bool IsFloat(WaveFormat fmt) =>
            fmt.Encoding == WaveFormatEncoding.IeeeFloat
            || (fmt is WaveFormatExtensible ext && ext.SubFormat == SubtypeIeeeFloat);
        private static float ReadSample(byte[] buf, int offset, int bytesPerSample, bool isFloat)
        {
            if (isFloat)
            {
                if (bytesPerSample == 4) return BitConverter.ToSingle(buf, offset);
                if (bytesPerSample == 8) return (float)BitConverter.ToDouble(buf, offset);
                return 0f;
            }
            return bytesPerSample switch
            {
                2 => BitConverter.ToInt16(buf, offset) / 32768f,
                3 => (buf[offset] | (buf[offset + 1] << 8) | ((sbyte)buf[offset + 2] << 16)) / 8388608f,
                4 => BitConverter.ToInt32(buf, offset) / 2147483648f,
                1 => (buf[offset] - 128) / 128f,
                _ => 0f,
            };
        }
        public void Push(byte[] buf, int bytes)
        {
            var ch = _fmt.Channels;
            var bytesPerSample = _fmt.BitsPerSample / 8;
            var frameBytes = _fmt.BlockAlign > 0 ? _fmt.BlockAlign : bytesPerSample * ch;
            if (ch <= 0 || bytesPerSample <= 0 || frameBytes <= 0 || bytes < frameBytes) return;
            var frames = bytes / frameBytes;
            var mono = new float[frames];
            var isFloat = IsFloat(_fmt);
            for (var f = 0; f < frames; f++)
            {
                var frameOffset = f * frameBytes;
                float sum = 0;
                for (var c = 0; c < ch; c++)
                    sum += ReadSample(buf, frameOffset + c * bytesPerSample, bytesPerSample, isFloat);
                mono[f] = sum / ch;
            }
            var step = (double)_fmt.SampleRate / TargetRate;
            var outList = new List<float>((int)(frames / step) + 2);
            var i = _phase;
            while (i < frames)
            {
                var idx = (int)i;
                var frac = (float)(i - idx);
                var a = idx > 0 ? mono[idx - 1] : _last;
                var b = mono[idx];
                outList.Add(a + (b - a) * frac);
                i += step;
            }
            _phase = i - frames;
            if (frames > 0) _last = mono[frames - 1];
            lock (_lock) _pending.AddRange(outList);
        }
        public float[] Take(int max)
        {
            lock (_lock)
            {
                var n = Math.Min(max, _pending.Count);
                var arr = _pending.GetRange(0, n).ToArray();
                _pending.RemoveRange(0, n);
                return arr;
            }
        }
        public int Available { get { lock (_lock) return _pending.Count; } }
    }
    private sealed class BlockingProvider : IWaveProvider
    {
        private readonly Queue<byte[]> _chunks = new();
        private byte[]? _current;
        private int _offset;
        private bool _ended;
        public WaveFormat WaveFormat { get; } = new WaveFormat(TargetRate, 16, 2);
        public void Push(byte[] chunk) { lock (_chunks) { _chunks.Enqueue(chunk); Monitor.PulseAll(_chunks); } }
        public void End() { lock (_chunks) { _ended = true; Monitor.PulseAll(_chunks); } }
        public int Read(byte[] buffer, int offset, int count)
        {
            var written = 0;
            while (written < count)
            {
                if (_current is null || _offset >= _current.Length)
                {
                    lock (_chunks)
                    {
                        while (_chunks.Count == 0 && !_ended) Monitor.Wait(_chunks);
                        if (_chunks.Count == 0) return written;
                        _current = _chunks.Dequeue();
                        _offset = 0;
                    }
                }
                var n = Math.Min(count - written, _current.Length - _offset);
                Buffer.BlockCopy(_current, _offset, buffer, offset + written, n);
                _offset += n;
                written += n;
            }
            return written;
        }
    }
    private sealed class SessionWatch : System.Windows.Forms.NativeWindow, IDisposable
    {
        private const int WM_QUERYENDSESSION = 0x0011;
        private const int WM_ENDSESSION = 0x0016;
        private readonly Action _ending;
        private readonly Action _endNow;
        private bool _asked;
        public SessionWatch(Action ending, Action endNow)
        {
            _ending = ending;
            _endNow = endNow;
            CreateHandle(new System.Windows.Forms.CreateParams());
        }
        protected override void WndProc(ref System.Windows.Forms.Message m)
        {
            if (m.Msg == WM_QUERYENDSESSION)
            {
                if (!_asked)
                {
                    _asked = true;
                    Native.ShutdownBlockReasonCreate(Handle, "Atlas is saving your meeting recording");
                    _ending();
                }
                m.Result = IntPtr.Zero;
                return;
            }
            if (m.Msg == WM_ENDSESSION && m.WParam != IntPtr.Zero)
            {
                _endNow();
                m.Result = IntPtr.Zero;
                return;
            }
            base.WndProc(ref m);
        }
        public void Dispose() => DestroyHandle();
    }
    private static string? DefaultId(DataFlow flow)
    {
        try
        {
            using var en = new MMDeviceEnumerator();
            return en.GetDefaultAudioEndpoint(flow, flow == DataFlow.Render ? Role.Multimedia : Role.Console).ID;
        }
        catch { return null; }
    }
    private static uint? AtlasPid()
    {
        var tree = ProcessTree.Snapshot();
        if (!tree.TryGetValue((uint)Environment.ProcessId, out var me)) return null;
        return tree.TryGetValue(me.Parent, out var parent) && parent.Image == "atlas.exe" ? me.Parent : null;
    }
    public static int Run(string outputPath, string?[] microphones)
    {
        MediaFoundationApi.Startup();
        try
        {
            using var take = new Take(outputPath, microphones);
            take.Start();
            return take.Record();
        }
        catch (Exception ex)
        {
            MeetingOutput.EmitErr($"record: capture could not start: {ex.Message}");
            return 2;
        }
        finally { MediaFoundationApi.Shutdown(); }
    }

    private sealed class Take : IDisposable
    {
        private readonly string?[] microphones;
        private readonly uint? atlasPid;
        private IWaveIn? sys;
        private InputCapture? mic;
        private bool followsDevices;
        private readonly Leg sysLeg;
        private readonly Leg micLeg = new(WaveFormat.CreateIeeeFloatWaveFormat(TargetRate, 1));
        private string? microphoneCandidates;
        private bool sysDied, micDied;
        private bool readyEmitted, initialMicSilent;
        private string? sysId, micId;
        private readonly BlockingProvider provider = new();
        private readonly ManualResetEventSlim stopping = new(false);
        private readonly ManualResetEventSlim finished = new(false);
        private readonly Thread encoder;
        private Exception? encodeError;
        private bool encoderStarted;
        private long totalMs, audibleMs, sysMs, micMs;
        private bool micSilentWarned;
        private readonly int windowSamples = TargetRate * WindowMs / 1000;

        public Take(string outputPath, string?[] microphones)
        {
            this.microphones = microphones;
            atlasPid = AtlasPid();
            if (atlasPid is uint pid)
            {
                try
                {
                    sys = Task.Run(() => new ProcessLoopbackCapture(pid)).GetAwaiter().GetResult();
                    followsDevices = true;
                }
                catch (Exception ex)
                {
                    MeetingOutput.EmitErr($"record: own-audio exclusion unavailable ({ex.Message}); recording all system audio");
                }
            }
            sys ??= new WasapiLoopbackCapture();
            sysLeg = new Leg(sys.WaveFormat);
            WireSystem(sys);
            sysId = followsDevices ? null : DefaultId(DataFlow.Render);
            encoder = new Thread(() =>
            {
                try { MediaFoundationEncoder.EncodeToAac(provider, outputPath, BitRate); }
                catch (Exception ex) { encodeError = ex; stopping.Set(); }
            }) { IsBackground = false };
        }

        private void WireSystem(IWaveIn source)
        {
            source.DataAvailable += (_, e) => { if (ReferenceEquals(source, sys)) sysLeg.Push(e.Buffer, e.BytesRecorded); };
            source.RecordingStopped += (_, e) => { if (ReferenceEquals(source, sys) && e.Exception is not null) sysDied = true; };
        }
        private void WireMic(IWaveIn source)
        {
            source.DataAvailable += (_, e) => micLeg?.Push(e.Buffer, e.BytesRecorded);
            source.RecordingStopped += (_, e) => { if (ReferenceEquals(source, mic) && e.Exception is not null) micDied = true; };
        }

        public void Start()
        {
            sys!.StartRecording();
            FollowMic();
            encoder.Start();
            encoderStarted = true;
            MeetingOutput.Emit("ready");
            readyEmitted = true;
            if (initialMicSilent) MeetingOutput.Emit("warning mic_silent");
            new Thread(() =>
            {
                string? line;
                while ((line = Console.In.ReadLine()) != null) if (line.Trim() == "stop") break;
                stopping.Set();
            }) { IsBackground = true }.Start();
            Console.CancelKeyPress += OnCancel;
            WatchSession();
        }
        private void OnCancel(object? sender, ConsoleCancelEventArgs args)
        {
            args.Cancel = true;
            stopping.Set();
        }
        private void WatchSession()
        {
            var session = new Thread(() =>
            {
                using var watch = new SessionWatch(
                    ending: () =>
                    {
                        MeetingOutput.Emit("session-ending");
                        ThreadPool.QueueUserWorkItem(_ => { if (!stopping.Wait(15_000)) stopping.Set(); });
                    },
                    endNow: () => { stopping.Set(); finished.Wait(8_000); });
                System.Windows.Forms.Application.Run();
            }) { IsBackground = true };
            session.SetApartmentState(ApartmentState.STA);
            session.Start();
        }

        public int Record()
        {
            var clock = Stopwatch.StartNew();
            long emitted = 0, nextDeviceCheck = 2_000;
            while (!stopping.IsSet)
            {
                Thread.Sleep(WindowMs);
                var due = clock.ElapsedMilliseconds / WindowMs;
                while (emitted < due) { EmitWindow(); emitted++; }
                if (!micSilentWarned && micLeg is not null && totalMs >= MicSilentCheckMs && micMs == 0 && sysMs > 0)
                {
                    micSilentWarned = true;
                    MeetingOutput.Emit("warning mic_silent");
                }
                if (clock.ElapsedMilliseconds >= nextDeviceCheck)
                {
                    nextDeviceCheck = clock.ElapsedMilliseconds + 2_000;
                    FollowOutput();
                    FollowMic();
                }
            }
            StopCapture();
            if (encodeError is not null)
            {
                MeetingOutput.EmitErr($"record: encoder failed: {encodeError.Message}");
                return 1;
            }
            MeetingOutput.Emit($"audible audible_ms={audibleMs} total_ms={totalMs} sys_ms={sysMs} mic_ms={micMs}");
            return 0;
        }
        private void EmitWindow()
        {
            var system = sysLeg.Take(windowSamples);
            var microphone = micLeg?.Take(windowSamples) ?? Array.Empty<float>();
            var chunk = new byte[windowSamples * 4];
            float sysSq = 0, micSq = 0;
            for (var i = 0; i < windowSamples; i++)
            {
                var sv = i < system.Length ? system[i] : 0f;
                var mv = i < microphone.Length ? microphone[i] : 0f;
                sysSq += sv * sv;
                micSq += mv * mv;
                var left = (short)(Math.Clamp(sv, -1f, 1f) * 32767f);
                var right = (short)(Math.Clamp(mv, -1f, 1f) * 32767f);
                chunk[i * 4] = (byte)(left & 0xff);
                chunk[i * 4 + 1] = (byte)((left >> 8) & 0xff);
                chunk[i * 4 + 2] = (byte)(right & 0xff);
                chunk[i * 4 + 3] = (byte)((right >> 8) & 0xff);
            }
            provider.Push(chunk);
            var sysRms = MathF.Sqrt(sysSq / windowSamples);
            var micRms = MathF.Sqrt(micSq / windowSamples);
            totalMs += WindowMs;
            if (sysRms > AudibleRms) sysMs += WindowMs;
            if (micRms > AudibleRms) micMs += WindowMs;
            if (sysRms > AudibleRms || micRms > AudibleRms) audibleMs += WindowMs;
        }
        private void FollowOutput()
        {
            if (followsDevices)
            {
                if (!sysDied) return;
                MeetingOutput.Emit("warning capture_stalled");
                try
                {
                    sys?.StopRecording();
                    sys?.Dispose();
                    sys = null;
                    IWaveIn fresh;
                    if (atlasPid is uint pid)
                    {
                        try
                        {
                            fresh = Task.Run(() => new ProcessLoopbackCapture(pid)).GetAwaiter().GetResult();
                        }
                        catch (Exception ex)
                        {
                            MeetingOutput.EmitErr($"record: process loopback recovery failed ({ex.Message}); falling back to all system audio");
                            followsDevices = false;
                            fresh = new WasapiLoopbackCapture();
                            sysId = DefaultId(DataFlow.Render);
                        }
                    }
                    else
                    {
                        followsDevices = false;
                        fresh = new WasapiLoopbackCapture();
                        sysId = DefaultId(DataFlow.Render);
                    }
                    sys = fresh;
                    sysLeg.Reformat(fresh.WaveFormat);
                    sysDied = false;
                    WireSystem(fresh);
                    fresh.StartRecording();
                    MeetingOutput.EmitErr("record: system audio capture recovered");
                }
                catch (Exception ex)
                {
                    sysDied = true;
                    MeetingOutput.EmitErr($"record: could not recover system audio capture: {ex.Message}");
                }
                return;
            }
            var now = DefaultId(DataFlow.Render);
            if (now is null || (now == sysId && !sysDied)) return;
            if (sysDied) MeetingOutput.Emit("warning capture_stalled");
            try
            {
                sys?.StopRecording();
                sys?.Dispose();
                sys = null;
                var fresh = new WasapiLoopbackCapture();
                sys = fresh;
                sysLeg.Reformat(fresh.WaveFormat);
                sysDied = false;
                WireSystem(fresh);
                fresh.StartRecording();
                sysId = now;
                MeetingOutput.EmitErr("record: the output device changed; following it");
            }
            catch (Exception ex) { sysDied = true; MeetingOutput.EmitErr($"record: could not follow the output device: {ex.Message}"); }
        }
        private void FollowMic()
        {
            List<string> candidates;
            try { candidates = AudioInputs.Candidates(microphones); }
            catch { return; } // A failed scan is unknown, not evidence that a working input disappeared.
            if (mic is { Stopped: true }) micDied = true;
            var signature = string.Join("\n", candidates);
            if (signature == microphoneCandidates && !micDied && mic is not null) return;
            bool checkedBefore = microphoneCandidates is not null;
            microphoneCandidates = signature;
            if (mic is not null && !micDied && candidates.FirstOrDefault() == micId) return;
            if (checkedBefore && micDied) MeetingOutput.Emit("warning capture_stalled");
            try
            {
                mic?.StopRecording();
                mic?.Dispose();
                mic = null;
                var fresh = AudioInputs.Open(microphones, input => { micLeg.Reformat(input.WaveFormat); WireMic(input); });
                mic = fresh;
                micDied = false;
                micId = fresh.Id;
                MeetingOutput.EmitErr("record: the microphone changed; following it");
            }
            catch (Exception ex)
            {
                micDied = true;
                if (readyEmitted) MeetingOutput.Emit("warning mic_silent");
                else initialMicSilent = true;
                MeetingOutput.EmitErr($"record: could not follow the microphone: {ex.Message}");
            }
        }
        private void StopCapture()
        {
            try { sys?.StopRecording(); } catch { }
            try { mic?.StopRecording(); } catch { }
            provider.End();
            if (encoderStarted) encoder.Join();
            finished.Set();
        }
        public void Dispose()
        {
            stopping.Set();
            StopCapture();
            sys?.Dispose();
            mic?.Dispose();
            Console.CancelKeyPress -= OnCancel;
        }
    }
}
