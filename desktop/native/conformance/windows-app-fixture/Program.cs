// A throwaway app for the Windows app-* conformance checks: a field, a password, a button, a slow button, a slow field, a long text, behind every other window.
// It never activates, so the checks drive an app in the background as Atlas does; it prints "ready"
// once its window is up and quits when stdin closes. Each stdin line is a request's label, which it
// echoes as "watch <line>", or `stuck` (open the stuck window) or `stall` (hang that window's
// thread through the next request).
using System.Drawing;
using System.Runtime.InteropServices;
using System.Windows.Forms;

internal static class Program
{
    [STAThread]
    private static void Main()
    {
        Application.EnableVisualStyles();
        Application.Run(new Fixture());
    }
}

internal sealed class Fixture : Form
{
    private static readonly IntPtr Bottom = new(1);
    private const uint NoMoveSizeOrActivate = 0x0002 | 0x0001 | 0x0010;
    private const uint FirstVisibleLine = 0x00CE;
    private readonly Label label = new() { Text = "Pressed 0", Bounds = new Rectangle(460, 22, 160, 20) };
    private readonly Label slowLabel = new() { Text = "Slow pressed 0", Bounds = new Rectangle(130, 394, 200, 20) };
    private int presses;
    private int slowPresses;
    private bool pressDelayed;
    private string request = "startup";
    private Stuck? stuck;
    private bool stall;

    public Fixture()
    {
        Text = "Atlas conformance fixture";
        StartPosition = FormStartPosition.Manual;
        Location = new Point(120, 120);
        ClientSize = new Size(640, 430);
        var field = new DelayedEdit { AccessibleName = "Type here", Bounds = new Rectangle(20, 20, 300, 24) };
        var secret = new TextBox
        {
            AccessibleName = "Secret", UseSystemPasswordChar = true, Text = "fixture-password",
            Bounds = new Rectangle(20, 56, 300, 24),
        };
        var button = new Button { Text = "Count", Bounds = new Rectangle(340, 18, 100, 28) };
        button.Click += (_, _) => label.Text = $"Pressed {++presses}";
        var slow = new Button { Text = "Slow", Bounds = new Rectangle(20, 390, 100, 28) };
        var patient = new PatientEdit(() => Volatile.Read(ref request))
        {
            AccessibleName = "Patient", Bounds = new Rectangle(340, 392, 280, 24),
        };
        slow.Click += (_, _) =>
        {
            Thread.Sleep(1800);
            slowLabel.Text = $"Slow pressed {++slowPresses}";
        };
        var text = new TextBox
        {
            AccessibleName = "Long text", Multiline = true, ScrollBars = ScrollBars.Both, WordWrap = false,
            Bounds = new Rectangle(20, 120, 600, 260),
            Text = string.Join("\r\n", Enumerable.Range(0, 300).Select(n => $"Atlas conformance line {n}")),
        };
        var readOnly = new TextBox
        {
            AccessibleName = "Read only", ReadOnly = true, Text = "Keep this value",
            Bounds = new Rectangle(20, 86, 300, 24),
        };
        var disabledButton = new Button
        {
            Text = "Disabled", Enabled = false, Bounds = new Rectangle(340, 86, 100, 24),
        };
        disabledButton.Click += (_, _) => label.Text = $"Pressed {++presses}";
        var top = new Label { Text = "Top line 0", Bounds = new Rectangle(340, 58, 280, 20) };
        var left = new Label { Text = "Left position 0", Bounds = new Rectangle(460, 86, 160, 24) };
        var watch = new System.Windows.Forms.Timer { Interval = 50 };
        watch.Tick += (_, _) =>
        {
            top.Text = $"Top line {SendMessage(text.Handle, FirstVisibleLine, 0, 0)}";
            left.Text = $"Left position {GetScrollPos(text.Handle, 0)}";
        };
        watch.Start();
        Controls.AddRange([field, secret, button, label, top, text, readOnly, disabledButton, left, slow, slowLabel, patient]);
    }

    protected override bool ShowWithoutActivation => true;

    protected override void OnShown(EventArgs e)
    {
        base.OnShown(e);
        SetWindowPos(Handle, Bottom, 0, 0, 0, 0, NoMoveSizeOrActivate);
        Console.WriteLine("ready");
        Console.Out.Flush();
        new Thread(() =>
        {
            while (Console.ReadLine() is { } line)
            {
                BeginInvoke(new Action(() =>
                {
                    if (line == "stuck") stuck = Stuck.Open();
                    else if (line == "stall") stall = true;
                    else
                    {
                        if (stall) stuck?.Stall();
                        stall = false;
                        Volatile.Write(ref request, line);
                    }
                    Console.WriteLine($"watch {line}");
                    Console.Out.Flush();
                }));
            }
            BeginInvoke(new Action(Close));
        }) { IsBackground = true }.Start();
    }

    // The first press answers 1.2 s late: a slow app's press is still confirmed inside the request's 3 s.
    protected override void WndProc(ref Message message)
    {
        if (message.Msg == 0x0111 && !pressDelayed && ((long)message.WParam >> 16 & 0xFFFF) == 0
            && message.LParam != IntPtr.Zero)
        {
            pressDelayed = true;
            Thread.Sleep(1200);
        }
        base.WndProc(ref message);
    }

    protected override void OnActivated(EventArgs e)
    {
        Console.WriteLine($"activated {Volatile.Read(ref request)}");
        Console.Out.Flush();
        base.OnActivated(e);
    }

    [DllImport("user32.dll")]
    private static extern int GetScrollPos(IntPtr window, int bar);

    [DllImport("user32.dll")]
    private static extern IntPtr SendMessage(IntPtr hWnd, uint message, IntPtr wParam, IntPtr lParam);

    [DllImport("user32.dll")]
    private static extern bool SetWindowPos(IntPtr hWnd, IntPtr after, int x, int y, int width, int height, uint flags);
}

// The first native insertion answers 650 ms late and the first replacement 1.2 s late: a slow
// app's write is still confirmed inside the request's 3 s.
internal sealed class DelayedEdit : TextBox
{
    private bool delayed;
    private bool replaceDelayed;

    protected override void WndProc(ref Message message)
    {
        if (message.Msg == 0x00C2 && !delayed)
        {
            delayed = true;
            Thread.Sleep(650);
        }
        if (message.Msg == 0x000C && !replaceDelayed && Marshal.PtrToStringUni(message.LParam) is { Length: > 0 })
        {
            replaceDelayed = true;
            Thread.Sleep(1200);
        }
        base.WndProc(ref message);
    }
}

internal sealed class PatientEdit(Func<string> request) : TextBox
{
    private const int GetText = 0x000D, GetTextLength = 0x000E, GetSelection = 0x00B0, SetSelection = 0x00B1,
        ReplaceSelection = 0x00C2;
    private const int EachMessageMs = 450, ReadbackMs = 1900;
    private bool inserted;

    protected override void WndProc(ref Message message)
    {
        if (InSendMessage() && request().EndsWith(": app-type"))
        {
            if (message.Msg == ReplaceSelection) inserted = true;
            if (message.Msg is GetText or GetTextLength or GetSelection or SetSelection or ReplaceSelection)
                Thread.Sleep(message.Msg == GetText && inserted ? ReadbackMs : EachMessageMs);
        }
        base.WndProc(ref message);
    }

    [DllImport("user32.dll")]
    private static extern bool InSendMessage();
}

// A window on a thread of its own that can stop answering for 6 s, past the desktop's 5 s, as a
// hung app does: UI Automation and PrintWindow wait on that thread, while the main window, whose
// thread reads the request labels, keeps answering.
internal sealed class Stuck : Form
{
    private const int StallMs = 6000;
    private static readonly IntPtr Bottom = new(1);
    private const uint NoMoveSizeOrActivate = 0x0002 | 0x0001 | 0x0010;
    private int clicks;

    private Stuck()
    {
        Text = "Atlas stuck fixture";
        StartPosition = FormStartPosition.Manual;
        Location = new Point(160, 160);
        ClientSize = new Size(320, 100);
        var label = new Label { Text = "Stuck clicks 0", Bounds = new Rectangle(20, 20, 200, 40) };
        label.MouseDown += (_, _) => label.Text = $"Stuck clicks {++clicks}";
        Controls.Add(label);
    }

    /// Shown behind the main window, which stays the app's frontmost.
    public static Stuck Open()
    {
        Stuck? opened = null;
        var shown = new ManualResetEventSlim();
        var thread = new Thread(() =>
        {
            opened = new Stuck();
            opened.Shown += (_, _) =>
            {
                SetWindowPos(opened.Handle, Bottom, 0, 0, 0, 0, NoMoveSizeOrActivate);
                shown.Set();
            };
            Application.Run(opened);
        }) { IsBackground = true };
        thread.SetApartmentState(ApartmentState.STA);
        thread.Start();
        shown.Wait();
        return opened!;
    }

    /// Returns once the window's thread has stopped answering.
    public void Stall()
    {
        var asleep = new ManualResetEventSlim();
        BeginInvoke(new Action(() =>
        {
            asleep.Set();
            Thread.Sleep(StallMs);
        }));
        asleep.Wait();
    }

    protected override bool ShowWithoutActivation => true;

    protected override void OnActivated(EventArgs e)
    {
        Console.WriteLine("activated stuck window");
        Console.Out.Flush();
        base.OnActivated(e);
    }

    [DllImport("user32.dll")]
    private static extern bool SetWindowPos(IntPtr hWnd, IntPtr after, int x, int y, int width, int height, uint flags);
}
