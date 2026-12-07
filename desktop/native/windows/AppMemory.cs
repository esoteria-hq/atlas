// What the helper keeps of each app between app-* requests: its latest snapshot and the element its last click, press or app-type used.
//
// A request's worker the helper stopped waiting for can still write here while a request to
// another app reads, so one lock guards both maps. A worker keeps something only while the helper
// still waits for it, and once it has, the helper waits for its reply: a request is never answered
// `automation_failed` after changing what later requests act on.
using System.Windows.Automation;

internal static class AppMemory
{
    private static readonly Lock Guard = new();
    private static readonly Dictionary<int, (string Token, List<AutomationElement> Elements)> Snapshots = new();
    private static readonly Dictionary<int, AutomationElement> Used = new();

    /// The app's new latest `app-state`; the token later requests name it by.
    public static string SaveSnapshot(int pid, List<AutomationElement> elements, Deadline request)
    {
        var token = Guid.NewGuid().ToString("N")[..8];
        Keep(request, () =>
        {
            foreach (var gone in Snapshots.Keys.Where(key => !Running(key)).ToList()) Snapshots.Remove(gone);
            Snapshots[pid] = (token, elements);
        });
        return token;
    }

    /// `snapshot_expired` for a state that isn't the app's latest, `element_not_found` for an id
    /// outside it or an element the app has since removed.
    public static AutomationElement Element(int pid, string snapshot, int id)
    {
        (string Token, List<AutomationElement> Elements) saved;
        lock (Guard)
            if (!Snapshots.TryGetValue(pid, out saved) || saved.Token != snapshot) throw new Refusal("snapshot_expired");
        if (id >= saved.Elements.Count) throw new Refusal("element_not_found");
        var element = saved.Elements[id];
        try { _ = element.Current.ControlType; }
        catch (ElementNotAvailableException) { throw new Refusal("element_not_found"); }
        return element;
    }

    public static void RememberUsed(int pid, AutomationElement element, Deadline request) =>
        Keep(request, () => Used[pid] = element);

    public static AutomationElement? LastUsed(int pid)
    {
        lock (Guard) return Used.GetValueOrDefault(pid);
    }

    /// Whether the helper may answer the request `automation_failed` without its worker: false once
    /// the worker has kept something, as then only its reply is left to build.
    public static bool Abandon(Deadline request)
    {
        lock (Guard)
        {
            if (request.Kept) return false;
            request.Abandoned = true;
            return true;
        }
    }

    private static void Keep(Deadline request, Action write)
    {
        lock (Guard)
        {
            if (request.Abandoned) throw new Refusal("automation_failed");
            request.Kept = true;
            write();
        }
    }

    private static bool Running(int pid)
    {
        try { return !System.Diagnostics.Process.GetProcessById(pid).HasExited; }
        catch { return false; }
    }
}
