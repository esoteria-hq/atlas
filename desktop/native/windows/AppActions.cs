// The element actions exposed by app-state: native Button notifications, otherwise UI Automation pattern methods.
using System.Windows.Automation;

/// `Listed` reads the element's cached properties (from `AppState`'s cache request); `Perform`
/// takes the live pattern.
internal sealed record AppAction(
    string Name, AutomationPattern Pattern, AutomationProperty Available,
    Func<AutomationElement, bool> Listed, Action<object> Perform)
{
    /// Nearly every list item has it, so it doesn't make an element worth listing.
    public const string Ambient = "ScrollIntoView";

    private static readonly AppAction Invoke = new(
        "Invoke", InvokePattern.Pattern, AutomationElement.IsInvokePatternAvailableProperty,
        _ => true, pattern => ((InvokePattern)pattern).Invoke());
    private static readonly AppAction Toggle = new(
        "Toggle", TogglePattern.Pattern, AutomationElement.IsTogglePatternAvailableProperty,
        _ => true, pattern => ((TogglePattern)pattern).Toggle());
    private static readonly AppAction Select = new(
        "Select", SelectionItemPattern.Pattern, AutomationElement.IsSelectionItemPatternAvailableProperty,
        _ => true, pattern => ((SelectionItemPattern)pattern).Select());

    public static readonly AppAction[] All =
    [
        Invoke, Toggle, Select,
        new("Expand", ExpandCollapsePattern.Pattern, AutomationElement.IsExpandCollapsePatternAvailableProperty,
            element => ExpandState(element) is ExpandCollapseState.Collapsed or ExpandCollapseState.PartiallyExpanded,
            pattern => ((ExpandCollapsePattern)pattern).Expand()),
        new("Collapse", ExpandCollapsePattern.Pattern, AutomationElement.IsExpandCollapsePatternAvailableProperty,
            element => ExpandState(element) is ExpandCollapseState.Expanded,
            pattern => ((ExpandCollapsePattern)pattern).Collapse()),
        new(Ambient, ScrollItemPattern.Pattern, AutomationElement.IsScrollItemPatternAvailableProperty,
            _ => true, pattern => ((ScrollItemPattern)pattern).ScrollIntoView()),
    ];

    /// What one left click tries on an element, in order: a button, a check box, a list item or tab.
    public static readonly AppAction[] Presses = [Invoke, Toggle, Select];

    /// The properties `ListedFor` reads, for a cache request.
    public static IEnumerable<AutomationProperty> CachedProperties =>
        All.Select(action => action.Available).Distinct().Append(ExpandCollapsePattern.ExpandCollapseStateProperty);

    public static List<string> ListedFor(AutomationElement element) =>
        [.. All.Where(action => element.GetCachedPropertyValue(action.Available) is true && action.Listed(element))
            .Select(action => action.Name)];

    public static AppAction? Named(string name) => All.FirstOrDefault(action => action.Name == name);

    /// Performs it on the live element; false when the element doesn't support it now.
    public bool TryPerform(int pid, AutomationElement element)
    {
        if (Name == "Invoke" && AppButton.Invoke(pid, element)) return true;
        if (!element.TryGetCurrentPattern(Pattern, out var pattern)) return false;
        Perform(pattern);
        return true;
    }

    private static ExpandCollapseState? ExpandState(AutomationElement element) =>
        element.GetCachedPropertyValue(ExpandCollapsePattern.ExpandCollapseStateProperty, true) as ExpandCollapseState?;
}
