// Windows meeting capture from old Atlas: WASAPI system audio and microphone, stereo AAC.
using System.Diagnostics;
using System.Runtime.InteropServices;
using NAudio.CoreAudioApi;
using NAudio.CoreAudioApi.Interfaces;
using NAudio.MediaFoundation;
using NAudio.Wave;
internal sealed class ProcessLoopbackCapture : IWaveIn
{
    [ComImport, Guid("41D949AB-9862-444A-80F6-C261334DA5EB"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IActivateAudioInterfaceCompletionHandler
    {
        void ActivateCompleted(IActivateAudioInterfaceAsyncOperation activateOperation);
    }
    [ComImport, Guid("72A22D78-CDE4-431D-B8CC-843A71199B6D"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IActivateAudioInterfaceAsyncOperation
    {
        void GetActivateResult(out int activateResult, [MarshalAs(UnmanagedType.IUnknown)] out object activatedInterface);
    }
    [ComImport, Guid("94ea2b94-e9cc-49e0-c0ff-ee64ca8f5b90"), InterfaceType(ComInterfaceType.InterfaceIsIUnknown)]
    private interface IAgileObject { }
    private sealed class Completion : IActivateAudioInterfaceCompletionHandler, IAgileObject
    {
        public readonly ManualResetEventSlim Done = new(false);
        public void ActivateCompleted(IActivateAudioInterfaceAsyncOperation activateOperation) => Done.Set();
    }
    [DllImport("Mmdevapi.dll", ExactSpelling = true, PreserveSig = false)]
    private static extern void ActivateAudioInterfaceAsync(
        [MarshalAs(UnmanagedType.LPWStr)] string deviceInterfacePath,
        [In] ref Guid riid,
        IntPtr activationParams,
        IActivateAudioInterfaceCompletionHandler completionHandler,
        out IActivateAudioInterfaceAsyncOperation activationOperation);
    [StructLayout(LayoutKind.Sequential)]
    private struct ActivationParams
    {
        public int ActivationType;      // AUDIOCLIENT_ACTIVATION_TYPE_PROCESS_LOOPBACK = 1
        public uint TargetProcessId;
        public int ProcessLoopbackMode; // PROCESS_LOOPBACK_MODE_EXCLUDE_TARGET_PROCESS_TREE = 1
    }
    [StructLayout(LayoutKind.Sequential)]
    private struct BlobPropVariant
    {
        public ushort vt;
        public ushort r1, r2, r3;
        public uint cbSize;
        public IntPtr pBlobData;
    }
    private readonly AudioClient _client;
    private readonly AutoResetEvent _ready = new(false);
    private Thread? _thread;
    private volatile bool _stop;
    public WaveFormat WaveFormat { get; set; } = new WaveFormat(48_000, 16, 2);
    public event EventHandler<WaveInEventArgs>? DataAvailable;
    public event EventHandler<StoppedEventArgs>? RecordingStopped;
    public ProcessLoopbackCapture(uint excludeTreeOf)
    {
        var pParams = Marshal.AllocHGlobal(Marshal.SizeOf<ActivationParams>());
        var pVariant = Marshal.AllocHGlobal(Marshal.SizeOf<BlobPropVariant>());
        try
        {
            Marshal.StructureToPtr(new ActivationParams { ActivationType = 1, TargetProcessId = excludeTreeOf, ProcessLoopbackMode = 1 }, pParams, false);
            Marshal.StructureToPtr(new BlobPropVariant { vt = 65 /* VT_BLOB */, cbSize = (uint)Marshal.SizeOf<ActivationParams>(), pBlobData = pParams }, pVariant, false);
            var iid = typeof(IAudioClient).GUID;
            var done = new Completion();
            ActivateAudioInterfaceAsync("VAD\\Process_Loopback", ref iid, pVariant, done, out var op);
            if (!done.Done.Wait(5_000)) throw new TimeoutException("process loopback did not activate");
            op.GetActivateResult(out var hr, out var activated);
            Marshal.ThrowExceptionForHR(hr);
            _client = new AudioClient((IAudioClient)activated);
        }
        finally
        {
            Marshal.FreeHGlobal(pVariant);
            Marshal.FreeHGlobal(pParams);
        }
        _client.Initialize(
            AudioClientShareMode.Shared,
            AudioClientStreamFlags.Loopback | AudioClientStreamFlags.EventCallback |
            AudioClientStreamFlags.AutoConvertPcm | AudioClientStreamFlags.SrcDefaultQuality,
            2_000_000, 0, WaveFormat, Guid.Empty);
        _client.SetEventHandle(_ready.SafeWaitHandle.DangerousGetHandle());
    }
    public void StartRecording()
    {
        _stop = false;
        _thread = new Thread(Pump) { IsBackground = true };
        _thread.Start();
    }
    private void Pump()
    {
        Exception? error = null;
        try
        {
            var capture = _client.AudioCaptureClient;
            var block = WaveFormat.BlockAlign;
            _client.Start();
            while (!_stop)
            {
                _ready.WaitOne(100);
                for (var packet = capture.GetNextPacketSize(); packet != 0; packet = capture.GetNextPacketSize())
                {
                    var ptr = capture.GetBuffer(out var frames, out var flags);
                    var bytes = frames * block;
                    var buf = new byte[bytes];
                    if ((flags & AudioClientBufferFlags.Silent) == 0) Marshal.Copy(ptr, buf, 0, bytes);
                    capture.ReleaseBuffer(frames);
                    DataAvailable?.Invoke(this, new WaveInEventArgs(buf, bytes));
                }
            }
            _client.Stop();
        }
        catch (Exception e) { error = e; }
        RecordingStopped?.Invoke(this, new StoppedEventArgs(error));
    }
    public void StopRecording()
    {
        _stop = true;
        _thread?.Join(2_000);
    }
    public void Dispose()
    {
        StopRecording();
        _client.Dispose();
        _ready.Dispose();
    }
}
