// The helper keeps only a digest and range until a confirmed edit needs an inverse.
import Foundation

struct WritingValue {
    let text: String
    let range: NSRange

    init?(_ text: String, _ range: NSRange) {
        let length = text.utf16.count
        guard length <= 1_000_000, range.location >= 0, range.location <= length,
            range.length >= 0, range.length <= min(20_000, length - range.location),
            Range(range, in: text) != nil
        else { return nil }
        self.text = text
        self.range = range
    }
}

/// Whether plain text put back in place of these runs looks as it did: every run has one ordinary
/// style, which the field gives its replacement too. A text view reports a font and a colour even
/// for plain text. A link, a list, an attachment or a second style can't be put back.
func oneOrdinaryStyle(_ runs: [[String: Any]]) -> Bool {
    let marks: Set<String> = ["AXMisspelled", "AXMarkedMisspelled", "AXAutocorrected"]
    let styles: Set<String> = [
        "AXFont", "AXForegroundColor", "AXBackgroundColor", "AXNaturalLanguageText",
    ]
    let kept = runs.map { run in run.filter { !marks.contains($0.key) } }
    guard kept.allSatisfy({ $0.keys.allSatisfy(styles.contains) }) else { return false }
    return kept.allSatisfy { NSDictionary(dictionary: $0).isEqual(to: kept[0]) }
}

protocol WritingField {
    func digest(_ text: String) -> Data
    func read() -> WritingValue?
    func canReplace(_ value: WritingValue) -> Bool
    func select(_ range: NSRange) -> Bool
    func replace(_ text: String) -> Bool
}

enum WritingFailure: String, Error {
    case changed = "target_changed"
    case unavailable = "not_insertable"
    case uncertain = "not_confirmed"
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
    }

    private var pending: Target?
    private var inverse: Undo?
    private let now: () -> TimeInterval
    private let pause: () -> Void

    init(now: @escaping () -> TimeInterval = { Date.timeIntervalSinceReferenceDate },
        pause: @escaping () -> Void = { Thread.sleep(forTimeInterval: 0.025) })
    {
        self.now = now
        self.pause = pause
    }

    /// Chromium, React and Electron show an edit a moment after they accept it. Reading again is
    /// safe. Nothing here ever writes again.
    private func settled(_ field: WritingField, text: String, range: NSRange) -> WritingValue? {
        for attempt in 0..<8 {
            if attempt > 0 { pause() }
            if let value = field.read(), value.range == range,
                value.text.utf8.elementsEqual(text.utf8)
            { return value }
        }
        return nil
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
            field.digest(value.text) == digest, let span = Range(range, in: value.text)
        else { return false }
        let selected = span.isEmpty ? nil : field.digest(String(value.text[span]))
        guard selected == selection else { return false }
        prepare(id, field: field, digest: digest, range: range)
        return true
    }

    private func prepare(_ id: String, field: WritingField, digest: Data, range: NSRange) {
        clear()
        pending = Target(id: id, field: field, digest: digest, range: range, deadline: now() + 300)
        DispatchQueue.main.asyncAfter(deadline: .now() + 300) { [weak self] in
            if self?.pending?.id == id { self?.pending = nil }
        }
    }

    func write(_ id: String, _ text: String) throws -> String {
        guard let target = pending, target.id == id else { throw WritingFailure.changed }
        pending = nil
        let field = target.field
        guard now() < target.deadline, let before = field.read(), target.matches(before),
            let range = Range(before.range, in: before.text)
        else { throw WritingFailure.changed }
        guard !text.isEmpty, !text.utf8.contains(0), text.utf16.count <= 20_000,
            before.range.length <= 8000
        else { throw WritingFailure.unavailable }
        let inserted = NSRange(location: before.range.location, length: text.utf16.count)
        let expected = before.text.replacingCharacters(in: range, with: text)
        let caret = NSRange(location: NSMaxRange(inserted), length: 0)
        guard expected.utf16.count <= 1_000_000, Range(inserted, in: expected) != nil,
            field.canReplace(before)
        else { throw WritingFailure.unavailable }
        guard let checked = field.read(), target.matches(checked), now() < target.deadline
        else { throw WritingFailure.changed }
        guard field.replace(text), let after = settled(field, text: expected, range: caret)
        else { throw WritingFailure.uncertain }
        let receipt = UUID().uuidString
        let post = Target(id: receipt, field: field, digest: field.digest(after.text),
            range: caret, deadline: now() + 30)
        inverse = Undo(target: post, inserted: inserted, original: String(before.text[range]))
        DispatchQueue.main.asyncAfter(deadline: .now() + 30) { [weak self] in
            if self?.inverse?.target.id == receipt { self?.inverse = nil }
        }
        return receipt
    }

    func undo(_ id: String) throws {
        guard let undo = inverse, undo.target.id == id else { throw WritingFailure.changed }
        inverse = nil
        let target = undo.target
        let field = target.field
        guard now() < target.deadline, let after = field.read(), target.matches(after),
            let range = Range(undo.inserted, in: after.text),
            let span = WritingValue(after.text, undo.inserted), field.canReplace(span)
        else { throw WritingFailure.changed }
        let expected = after.text.replacingCharacters(in: range, with: undo.original)
        let caret = NSRange(location: undo.inserted.location + undo.original.utf16.count,
            length: 0)
        guard let current = field.read(), target.matches(current), now() < target.deadline
        else { throw WritingFailure.changed }
        guard field.select(undo.inserted),
            let selected = settled(field, text: after.text, range: undo.inserted),
            field.canReplace(selected), let checked = field.read(),
            checked.range == undo.inserted, checked.text.utf8.elementsEqual(after.text.utf8),
            now() < target.deadline, field.replace(undo.original),
            settled(field, text: expected, range: caret) != nil
        else { throw WritingFailure.uncertain }
    }
}
