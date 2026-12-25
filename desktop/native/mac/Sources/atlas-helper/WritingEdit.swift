// The helper keeps only a digest and range until a confirmed edit needs an inverse.
import Foundation

/// `range`'s place in `text`, when both its ends fall between whole characters. macOS's own
/// `Range(_:in:)` can also accept an end inside an emoji.
func characters(_ range: NSRange, in text: String) -> Range<String.Index>? {
    let units = text.utf16
    guard range.location >= 0, range.length >= 0,
        let start = units.index(units.startIndex, offsetBy: range.location, limitedBy: units.endIndex),
        let end = units.index(start, offsetBy: range.length, limitedBy: units.endIndex),
        let lower = String.Index(start, within: text), let upper = String.Index(end, within: text)
    else { return nil }
    return lower..<upper
}

struct WritingValue {
    let text: String
    let range: NSRange

    init?(_ text: String, _ range: NSRange) {
        let length = text.utf16.count
        guard length <= 1_000_000, range.location >= 0, range.location <= length,
            range.length >= 0, range.length <= min(20_000, length - range.location),
            characters(range, in: text) != nil
        else { return nil }
        self.text = text
        self.range = range
    }
}

/// Whether plain text put back in place of these runs looks as it did: every run has one ordinary
/// style, which the field gives its replacement too. A text view reports a font and a colour even
/// for plain text. A link, a list, an attachment or a second style can't be put back.
/// `next` is the run after a selection that ends its paragraph: the words put in its place join that
/// one, so it must sit the same way.
func oneOrdinaryStyle(_ runs: [[String: Any]], next: [String: Any]? = nil) -> Bool {
    let styles: Set<String> = [
        "AXFont", "AXForegroundColor", "AXBackgroundColor", "AXNaturalLanguageText",
        // The paragraph's own, which macOS reports for plain text too and a replacement keeps.
        alignment,
    ]
    let kept = runs.map(unmarked)
    guard kept.allSatisfy({ $0.keys.allSatisfy(styles.contains) }) else { return false }
    let looks = kept.map { NSDictionary(dictionary: $0) }
    guard looks.allSatisfy({ $0.isEqual(looks[0]) }) else { return false }
    guard let next, let last = kept.last else { return true }
    return NSDictionary(dictionary: next.filter { $0.key == alignment })
        .isEqual(NSDictionary(dictionary: last.filter { $0.key == alignment }))
}

private let alignment = "AXATextAlignmentValue"

/// A run without what a spelling check adds of its own accord.
private func unmarked(_ run: [String: Any]) -> [String: Any] {
    run.filter { !["AXMisspelled", "AXMarkedMisspelled", "AXAutocorrected"].contains($0.key) }
}

/// How a stretch of text looks: its styles in order and how far each runs.
struct WritingLook: Equatable {
    private var styles: [NSDictionary] = []
    private var lengths: [Int] = []

    init(_ runs: [(length: Int, style: [String: Any])]) {
        for run in runs {
            let style = NSDictionary(dictionary: unmarked(run.style))
            if let last = styles.last, last.isEqual(style) {
                lengths[lengths.count - 1] += run.length
            } else {
                styles.append(style)
                lengths.append(run.length)
            }
        }
    }
}

/// A title without what comes and goes while its document stays: an edited mark at either end and, on
/// a web page, whose address is compared as well, an unread count. Elsewhere "(2) Contract" may be
/// a document of its own.
func steadyTitle(_ title: String, page: Bool) -> String {
    var title = title.trimmingCharacters(in: .whitespacesAndNewlines)
    var marks = [#"^[•●*]\s*"#, #"\s*(?:[—–-]\s*Edited|[•●*])$"#]
    if page { marks.insert(#"\s*\([0-9]{1,6}\+?\)\s*"#, at: 0) }
    for mark in marks {
        if let found = title.range(of: mark, options: .regularExpression), found != title.startIndex..<title.endIndex {
            title.replaceSubrange(found, with: found.lowerBound == title.startIndex || found.upperBound == title.endIndex ? "" : " ")
        }
    }
    return title
}

protocol WritingField {
    func digest(_ text: String) -> Data
    func read() -> WritingValue?
    /// The same field after an edit, which may have changed what its window or page is called.
    func reread() -> (field: WritingField, value: WritingValue)?
    func canReplace(_ value: WritingValue) -> Bool
    /// How the value's range looks; nil when the app doesn't say.
    func look(_ value: WritingValue) -> WritingLook?
    func select(_ range: NSRange) -> Bool
    func replace(_ text: String) -> Bool
}

extension WritingField {
    func reread() -> (field: WritingField, value: WritingValue)? { read().map { (self, $0) } }
}

enum WritingFailure: String, Error {
    case changed = "target_changed"
    case unavailable = "not_insertable"
    case uncertain = "not_confirmed"
    /// The app took the edit and showed none of it: the field is as it was.
    case dropped = "not_applied"
}

/// Commands are serial. Consume each capability before the first operation it authorizes.
final class WritingSession {
    private struct Target {
        let id: String
        let field: WritingField
        let digest: Data
        let range: NSRange
        let deadline: TimeInterval

        func matches(_ value: WritingValue) -> Bool {
            range == value.range && digest == field.digest(value.text)
        }
    }

    private struct Undo {
        let target: Target
        let inserted: NSRange
        let original: String
        /// The inserted words' look as they went in, an emoji's own font and all.
        let look: WritingLook?
    }

    private var pending: Target?
    private var inverse: Undo?
    private let now: () -> TimeInterval
    private let pause: () -> Void
    private let later: (TimeInterval, @escaping () -> Void) -> Void

    /// Longer than the longest press and hearing its last words. The field is read again before any
    /// edit, so time alone makes no destination wrong.
    static let longest: TimeInterval = 15 * 60

    init(now: @escaping () -> TimeInterval = { Date.timeIntervalSinceReferenceDate },
        pause: @escaping () -> Void = { Thread.sleep(forTimeInterval: 0.025) },
        later: @escaping (TimeInterval, @escaping () -> Void) -> Void = {
            DispatchQueue.main.asyncAfter(deadline: .now() + $0, execute: $1)
        })
    {
        self.later = later
        self.now = now
        self.pause = pause
    }

    /// Chromium, React and Electron show an edit a moment after they accept it. Reading again is
    /// safe. Nothing here ever writes again.
    private func settled(_ field: WritingField, text: String, range: NSRange)
        -> (now: (field: WritingField, value: WritingValue)?, last: WritingValue?)
    {
        // A read of a browser's page is slow itself, so time bounds these as well as their number.
        let limit = ProcessInfo.processInfo.systemUptime + 0.3
        var last: WritingValue?
        for attempt in 0..<8 where attempt < 2 || ProcessInfo.processInfo.systemUptime < limit {
            if attempt > 0 { pause() }
            let now = field.reread()
            last = now?.value
            if let now, now.value.range == range, now.value.text.utf8.elementsEqual(text.utf8) {
                return (now, last)
            }
        }
        return (nil, last)
    }

    func clear() {
        pending = nil
        inverse = nil
    }

    func capture(_ field: WritingField) -> String? {
        clear()
        guard let value = field.read(), value.range.length <= 8000 else { return nil }
        let id = UUID().uuidString
        prepare(id, field: field, digest: field.digest(value.text), range: value.range)
        return id
    }

    var hasSelection: Bool { (pending?.range.length ?? 0) > 0 }

    /// Compose may supply a stamp from its earlier capture, never one taken at insertion time.
    func compose(_ id: String, field: WritingField, digest: Data, range: NSRange,
        selection: Data?) -> Bool
    {
        clear()
        guard range.length <= 8000, let value = field.read(), value.range == range,
            field.digest(value.text) == digest, let span = characters(range, in: value.text)
        else { return false }
        let selected = span.isEmpty ? nil : field.digest(String(value.text[span]))
        guard selected == selection else { return false }
        prepare(id, field: field, digest: digest, range: range)
        return true
    }

    private func prepare(_ id: String, field: WritingField, digest: Data, range: NSRange) {
        clear()
        pending = Target(id: id, field: field, digest: digest, range: range, deadline: now() + Self.longest)
        later(Self.longest) { [weak self] in
            if self?.pending?.id == id { self?.pending = nil }
        }
    }

    /// Whether the field is as it was captured, for a paste that goes wherever the caret is.
    func stillThere(_ id: String) -> Bool {
        guard let target = pending, target.id == id else { return false }
        pending = nil
        guard now() < target.deadline, let value = target.field.read() else { return false }
        return target.matches(value)
    }

    func write(_ id: String, _ text: String) throws -> String {
        guard let target = pending, target.id == id else { throw WritingFailure.changed }
        pending = nil
        let field = target.field
        guard now() < target.deadline, let before = field.read(), target.matches(before),
            let range = characters(before.range, in: before.text)
        else { throw WritingFailure.changed }
        guard !text.isEmpty, !text.utf8.contains(0), text.utf16.count <= 20_000,
            before.range.length <= 8000
        else { throw WritingFailure.unavailable }
        let inserted = NSRange(location: before.range.location, length: text.utf16.count)
        let expected = before.text.replacingCharacters(in: range, with: text)
        let caret = NSRange(location: NSMaxRange(inserted), length: 0)
        guard expected.utf16.count <= 1_000_000, characters(inserted, in: expected) != nil,
            field.canReplace(before)
        else { throw WritingFailure.unavailable }
        guard let checked = field.read(), target.matches(checked), now() < target.deadline
        else { throw WritingFailure.changed }
        let took = field.replace(text)
        let (found, last) = settled(field, text: expected, range: caret)
        guard took, let after = found else {
            if let last, target.matches(last) { throw WritingFailure.dropped }
            throw WritingFailure.uncertain
        }
        let receipt = UUID().uuidString
        let post = Target(id: receipt, field: after.field, digest: field.digest(after.value.text),
            range: caret, deadline: now() + 30)
        let look = before.range.length == 0
            ? nil : WritingValue(after.value.text, inserted).flatMap(after.field.look)
        inverse = Undo(target: post, inserted: inserted, original: String(before.text[range]), look: look)
        later(30) { [weak self] in
            if self?.inverse?.target.id == receipt { self?.inverse = nil }
        }
        return receipt
    }

    func undo(_ id: String) throws {
        guard let undo = inverse, undo.target.id == id else { throw WritingFailure.changed }
        inverse = nil
        let target = undo.target
        let field = target.field
        // What comes back takes the look of the words it replaces, so those must look as they did
        // when Atlas put them in. With nothing to bring back, they only go.
        func asWritten(_ value: WritingValue) -> Bool {
            undo.original.isEmpty || (undo.look != nil && field.look(value) == undo.look)
        }
        guard now() < target.deadline, let after = field.read(), target.matches(after),
            let range = characters(undo.inserted, in: after.text),
            let span = WritingValue(after.text, undo.inserted), asWritten(span)
        else { throw WritingFailure.changed }
        let expected = after.text.replacingCharacters(in: range, with: undo.original)
        let caret = NSRange(location: undo.inserted.location + undo.original.utf16.count,
            length: 0)
        guard let current = field.read(), target.matches(current), now() < target.deadline
        else { throw WritingFailure.changed }
        guard field.select(undo.inserted),
            let selected = settled(field, text: after.text, range: undo.inserted).now?.value,
            asWritten(selected), let checked = field.read(),
            checked.range == undo.inserted, checked.text.utf8.elementsEqual(after.text.utf8),
            now() < target.deadline, field.replace(undo.original),
            settled(field, text: expected, range: caret).now != nil
        else { throw WritingFailure.uncertain }
    }
}
