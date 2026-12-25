// swiftc mac/Sources/atlas-helper/WritingEdit.swift conformance/mac-writing.swift -o /tmp/atlas-writing
// A synthetic field. Only the adapter to Accessibility and CryptoKit is replaced here.
import Foundation

private final class Field: WritingField {
    var text = "one two one"
    var range = NSRange(location: 4, length: 3)
    var reads = 0
    var writes = 0
    var selects = 0
    var formatted = false
    var lost = false
    var changedAt = -1
    // How many reads an edit takes to show, as Chromium's do.
    var delay = 0
    private var shown: (text: String, range: NSRange)?
    private var hidden = 0
    var afterReplacement: () -> Void = {}
    var afterSelection: () -> Void = {}

    func digest(_ value: String) -> Data { Data(value.utf8) }

    func read() -> WritingValue? {
        reads += 1
        if reads == changedAt { range = NSRange(location: 0, length: 0) }
        if lost || expected.map({ $0 != title }) == true { return nil }
        if hidden > 0, let shown {
            hidden -= 1
            return WritingValue(shown.text, shown.range)
        }
        return WritingValue(text, range)
    }

    // What the window is called, which only a read before an edit minds.
    var title = "Notes"
    var expected: String?
    func reread() -> (field: WritingField, value: WritingValue)? {
        let named = expected
        expected = nil
        defer { expected = named == nil ? nil : title }
        return read().map { (self, $0) }
    }

    func canReplace(_ value: WritingValue) -> Bool { !formatted }
    // An emoji has a font of its own, as on a Mac.
    func look(_ value: WritingValue) -> WritingLook? {
        let words = String(value.text[characters(value.range, in: value.text)!])
        let runs = words.map { (String($0).utf16.count, ["AXFont": $0.isASCII ? "plain" : "emoji"] as [String: Any]) }
        return WritingLook(runs + (formatted ? [(0, ["AXFont": "bold"])] : []))
    }

    func select(_ newRange: NSRange) -> Bool {
        selects += 1
        (shown, hidden) = ((text, range), delay)
        range = newRange
        afterSelection()
        return true
    }

    var drops = false
    func replace(_ newText: String) -> Bool {
        writes += 1
        if drops { return true }
        (shown, hidden) = ((text, range), delay)
        text.replaceSubrange(Range(range, in: text)!, with: newText)
        range = NSRange(location: range.location + newText.utf16.count, length: 0)
        afterReplacement()
        return true
    }
}

@main
enum WritingTests {
    static func main() throws {
        var time: TimeInterval = 0
        let session = WritingSession(now: { time }, pause: {})
        let field = Field()
        let token = session.capture(field)!
        let edit = try session.write(token, "🌎")
        precondition(field.text == "one 🌎 one" && field.range == NSRange(location: 6, length: 0))
        precondition((try? session.write(token, "again")) == nil)
        try session.undo(edit)
        precondition(field.text == "one two one" && field.writes == 2 && field.selects == 1)
        precondition((try? session.undo(edit)) == nil && field.writes == 2)

        for sample in ["", "é", "e\u{301}", "🧑🏾‍💻", "🇮🇳", "مرحبا", "a\r\nb", "हैलो"] {
            let f = Field()
            f.text = sample
            f.range = NSRange(location: sample.utf16.count, length: 0)
            let receipt = try session.write(session.capture(f)!, " 👋🏽\nשלום")
            precondition(f.text.utf8.elementsEqual((sample + " 👋🏽\nשלום").utf8))
            try session.undo(receipt)
            precondition(f.text.utf8.elementsEqual(sample.utf8))
        }
        for range in [NSRange(location: 1, length: 1), NSRange(location: 0, length: 1),
                      NSRange(location: 3, length: 0), NSRange(location: 0, length: Int.max),
                      NSRange(location: -1, length: 0), NSRange(location: NSNotFound, length: 0)] {
            precondition(WritingValue("👍🏽", range) == nil, "\(range) splits an emoji")
        }
        precondition(WritingValue("e\u{301}", NSRange(location: 1, length: 0)) == nil)
        precondition(WritingValue("a\r\nb", NSRange(location: 2, length: 0)) == nil)
        let styled = Field()
        let styledReceipt = try session.write(session.capture(styled)!, "three")
        styled.formatted = true
        precondition((try? session.undo(styledReceipt)) == nil && styled.selects == 0)
        precondition(styled.writes == 1 && styled.text == "one three one")

        let over = Field()
        let overReceipt = try session.write(session.capture(over)!, "see 👋🏽")
        precondition(over.text == "one see 👋🏽 one")
        try session.undo(overReceipt)
        precondition(over.text == "one two one", "Undo brings a selection back after an emoji too")

        let emoji = Field()
        emoji.range = NSRange(location: 4, length: 0)
        let emojiReceipt = try session.write(session.capture(emoji)!, "👋🏽 ")
        emoji.formatted = true
        try session.undo(emojiReceipt)
        precondition(emoji.text == "one two one", "Undo takes out Atlas's own words in any font")

        let font = ["AXFontName": "Helvetica", "AXFontSize": 12] as [String: Any]
        // As a Mac reports plain text in a field and in a text view.
        let plain: [String: Any] = ["AXFont": font, "AXForegroundColor": "black", "AXATextAlignmentValue": 0]
        precondition(oneOrdinaryStyle([]) && oneOrdinaryStyle([[:]]) && oneOrdinaryStyle([plain]))
        // A misspelled word splits a run without styling it.
        precondition(oneOrdinaryStyle([plain, plain.merging(["AXMisspelled": true]) { a, _ in a }, plain]))
        let bold: [String: Any] = ["AXFont": ["AXFontName": "Helvetica-Bold", "AXFontSize": 12] as [String: Any],
            "AXForegroundColor": "black", "AXATextAlignmentValue": 0]
        let centred = plain.merging(["AXATextAlignmentValue": 2]) { _, b in b }
        for runs in [[plain, bold], [plain, centred], [plain, [:]], [plain.merging(["AXLink": "x"]) { a, _ in a }],
                     [["AXAttachment": "x"]], [["AXUnderline": 1]], [["AXListItemPrefix": "1."]]] {
            precondition(!oneOrdinaryStyle(runs), "\(runs)")
        }

        precondition(oneOrdinaryStyle([plain], next: bold), "A heading may end above plain text")
        precondition(!oneOrdinaryStyle([centred], next: plain) && !oneOrdinaryStyle([plain], next: centred),
            "Joining it would move the paragraph below")
        precondition(WritingLook([(2, plain), (3, plain.merging(["AXMisspelled": true]) { a, _ in a })])
            == WritingLook([(5, plain)]) && WritingLook([(5, plain)]) != WritingLook([(5, bold)]))

        let changedStyle = Field()
        let receipt2 = try session.write(session.capture(changedStyle)!, "three")
        changedStyle.afterSelection = { changedStyle.formatted = true }
        precondition((try? session.undo(receipt2)) == nil && changedStyle.writes == 1)

        let oversized = String(repeating: "a", count: 8001)
        let long = Field()
        long.text = oversized
        long.range = NSRange(location: 0, length: 8001)
        precondition(session.capture(long) == nil)
        long.range = NSRange(location: 0, length: 0)
        let longEdit = try session.write(session.capture(long)!, oversized)
        try session.undo(longEdit)
        precondition(long.text == oversized)

        for visible in [nil, "tw", "one", "two"] {
            let f = Field()
            let armed = session.compose("answer", field: f, digest: f.digest(f.text),
                range: f.range, selection: visible.map(f.digest))
            precondition(armed == (visible == "two"))
            precondition(((try? session.write("answer", "three")) != nil) == armed)
        }
        let stale = Field()
        let saved = session.capture(stale)!
        time += WritingSession.longest + 1
        precondition((try? session.write(saved, "late")) == nil && stale.writes == 0)
        let blank = Field()
        blank.text = "one     one"
        precondition(!session.compose("opaque", field: blank, digest: blank.digest(blank.text),
            range: blank.range, selection: nil))

        let speech = Field()
        let spoken = session.capture(speech)!
        time += 11 * 60
        precondition((try? session.write(spoken, "three")) != nil, "The longest dictation still goes in")

        let still = Field()
        let place = session.capture(still)!
        precondition(session.stillThere(place) && !session.stillThere(place) && still.writes == 0)
        let gone = Field()
        let left = session.capture(gone)!
        gone.range = NSRange(location: 0, length: 0)
        precondition(!session.stillThere(left) && (try? session.write(left, "x")) == nil)

        let deaf = Field()
        deaf.drops = true
        let heard = session.capture(deaf)!
        do {
            _ = try session.write(heard, "three")
            preconditionFailure("A dropped edit is no edit")
        } catch WritingFailure.dropped {}
        precondition(deaf.text == "one two one" && (try? session.write(heard, "three")) == nil)

        let renamed = Field()
        renamed.expected = "Notes"
        let named = session.capture(renamed)!
        renamed.afterReplacement = { renamed.title = "Notes — Edited" }
        let mark = try session.write(named, "three")
        renamed.afterReplacement = {}
        try session.undo(mark)
        precondition(renamed.text == "one two one")
        let moved = Field()
        moved.expected = "Notes"
        let stay = session.capture(moved)!
        moved.title = "Inbox"
        precondition((try? session.write(stay, "three")) == nil && moved.writes == 0)
        for (title, page, steady) in [("(3) Inbox", true, "Inbox"), ("(12+) Chat", true, "Chat"),
            ("Inbox (3) - me - Gmail", true, "Inbox - me - Gmail"), ("(3) Inbox", false, "(3) Inbox"),
            ("Notes — Edited", false, "Notes"), ("• main.swift", false, "main.swift"), ("report *", false, "report"),
            ("Edited", false, "Edited"), ("(3)", true, "(3)"), ("*", false, "*"),
            ("Self-Edited notes", true, "Self-Edited notes"), ("", true, "")] {
            precondition(steadyTitle(title, page: page) == steady, "\(title): \(steadyTitle(title, page: page))")
        }

        for delay in [1, 7, 8] {
            let slow = Field()
            slow.delay = delay
            let receipt = try? session.write(session.capture(slow)!, "three")
            precondition((receipt != nil) == (delay < 8) && slow.writes == 1)
            guard let receipt else { continue }
            try session.undo(receipt)
            precondition(slow.text == "one two one" && slow.writes == 2 && slow.selects == 1)
        }

        for change in 0..<6 {
            let f = Field()
            let saved = session.capture(f)!
            switch change {
            case 0: f.text = "one TWO one"
            case 1: f.range = NSRange(location: 0, length: 3)
            case 2: f.lost = true
            case 3: f.changedAt = f.reads + 2
            case 4: f.formatted = true
            default: _ = session.capture(Field())
            }
            precondition((try? session.write(saved, "one")) == nil && f.writes == 0)
        }
        for change in 0..<4 {
            let f = Field()
            let saved = session.capture(f)!
            f.afterReplacement = {
                switch change {
                case 0: f.text = "one two one"
                case 1: f.range = NSRange(location: 0, length: 0)
                case 2: f.lost = true
                default: f.text = "one one!"
                }
            }
            do {
                _ = try session.write(saved, "one")
                preconditionFailure("A matching substring cannot prove the edit")
            } catch WritingFailure.uncertain {}
            precondition((try? session.write(saved, "one")) == nil && f.writes == 1)
        }
        for change in 0..<6 {
            let f = Field()
            let receipt = try session.write(session.capture(f)!, "three")
            switch change {
            case 0: f.text += "!"
            case 1: f.range = NSRange(location: 0, length: 0)
            case 2: f.lost = true
            case 3: f.afterSelection = { f.text += "!" }
            case 4: time += 31
            default: _ = session.capture(Field())
            }
            precondition((try? session.undo(receipt)) == nil && f.writes == 1)
            precondition((try? session.undo(receipt)) == nil && f.writes == 1)
            precondition(f.selects == (change == 3 ? 1 : 0))
        }
        let dropped = Field()
        let receipt = try session.write(session.capture(dropped)!, "three")
        dropped.afterReplacement = { dropped.text = "one three one" }
        do {
            try session.undo(receipt)
            preconditionFailure("Undo requires exact restoration")
        } catch WritingFailure.uncertain {}
        precondition((try? session.undo(receipt)) == nil && dropped.writes == 2)
        print("PASS Swift writing: UTF-16, exact replacement, stale and lost targets, single use, expiry and undo")
    }
}
