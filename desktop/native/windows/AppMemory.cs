// What the helper keeps of each app between app-* requests: its latest snapshot and the element its last click, press or app-type used.
using System.Windows.Automation;

internal static class AppMemory
{
    private static readonly Lock Guard = new();
    private static readonly Dictionary<int, (string Token, List<AutomationElement> Elements)> Snapshots = new();
    private static readonly Dictionary<int, AutomationElement> Used = new();

    public static string SaveSnapshot(int pid, List<AutomationElement> elements, Deadline request)
    {
        var token = Guid.NewGuid().ToString("N")[..8];
        request.Writes.Keep(() =>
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
        request.Writes.Keep(() => Used[pid] = element);

    public static AutomationElement? LastUsed(int pid)
    {
        lock (Guard) return Used.GetValueOrDefault(pid);
    }

    private static bool Running(int pid)
    {
        try { return !System.Diagnostics.Process.GetProcessById(pid).HasExited; }
        catch { return false; }
    }

    internal sealed class Writes
    {
        private bool kept, abandoned;

        public bool TryAbandon()
        {
            lock (Guard)
            {
                if (kept) return false;
                abandoned = true;
                return true;
            }
        }

        /// Saving must be the request's last call to the app: once a worker has saved, the helper
        /// waits for it with no limit.
        public void Keep(Action write)
        {
            lock (Guard)
            {
                if (abandoned) throw new Refusal("automation_failed");
                kept = true;
                write();
            }
        }
    }
}
