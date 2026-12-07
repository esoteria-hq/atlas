// `app-type` inserts at the verified selection, using native EDIT messages when available, then reads back.
//
// Other UI Automation providers can only replace a field's whole value, so that path builds the
// new value from the old one with the text in place of the selection. The selection comes from the edit control itself for a Win32 edit
// box (EM_GETSEL, whose offsets are the value's), else from the text pattern when its text is the
// value, else the end of the field.
using System.Windows.Automation;
using System.Windows.Automation.Text;

internal static class AppText
{
    /// `not_insertable` for a field with no writable value, `not_confirmed` when the value read
    /// back isn't the one written, `automation_failed` when the app doesn't answer in time.
    public static void Insert(int pid, AutomationElement field, string text, Deadline deadline)
    {
        if (field.Current.IsPassword) throw new Refusal("secure_field");
        var native = AppEdit.Handle(pid, field);
        if (!field.TryGetCurrentPattern(ValuePattern.Pattern, out var found) || found is not ValuePattern value
            || value.Current.IsReadOnly) throw new Refusal("not_insertable");
        var before = native is { } source ? AppEdit.Read(pid, source, deadline) : value.Current.Value ?? "";
        var selection = Selection(pid, field, before, deadline);
        if (native is not null && selection is null) throw new Refusal("not_insertable");
        var (start, end) = selection ?? (before.Length, before.Length);
        var after = before[..start] + text + before[end..];
        if (native is { } edit)
        {
            if (!AppEdit.Write(pid, edit, text, replaceSelection: true, expected: after, deadline))
                throw new Refusal("not_insertable");
        }
        else
        {
            try { value.SetValue(after); }
            catch (InvalidOperationException) { throw new Refusal("not_insertable"); }
        }
        if (native is null && value.Current.Value != after) throw new Refusal("not_confirmed");
        // The text is in: moving the caret after it is only tidying, so it takes what time is left.
        if (native is { } selected && deadline.Remaining is > 0 and var left)
            AppWin32.SendMessageTimeout(selected, AppWin32.EM_SETSEL, start + text.Length, start + text.Length,
                AppWin32.SMTO_ABORTIFHUNG, (uint)left, out _);
    }

    private static (int Start, int End)? Selection(int pid, AutomationElement field, string value, Deadline deadline)
    {
        if (AppEdit.Handle(pid, field) is { } edit)
        {
            // Both offsets packed in one result; -1 when either is past 65,535.
            var packed = AppWin32.Ask(edit, AppWin32.EM_GETSEL, 0, 0, deadline);
            if (packed is -1 or 0xFFFFFFFF) return null;
            int start = (int)(packed & 0xFFFF), end = (int)((packed >> 16) & 0xFFFF);
            return start <= end && end <= value.Length ? (start, end) : null;
        }
        if (!field.TryGetCurrentPattern(TextPattern.Pattern, out var found) || found is not TextPattern text) return null;
        var selected = text.GetSelection();
        var document = text.DocumentRange;
        if (selected.Length == 0 || document.GetText(-1) != value) return null;
        var leading = document.Clone();
        leading.MoveEndpointByRange(TextPatternRangeEndpoint.End, selected[0], TextPatternRangeEndpoint.Start);
        var offset = leading.GetText(-1).Length;
        var length = selected[0].GetText(-1).Length;
        return offset + length <= value.Length ? (offset, offset + length) : null;
    }
}
