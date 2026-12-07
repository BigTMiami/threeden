import Foundation

/// A Document's words, as lines the phone can show (Cycle 12). The server
/// has already cleaned the HTML (server/app/pages/clean.py), so only a few
/// kinds of line matter: headings, list items, checklist items, and plain
/// paragraphs. Bold, links and the like show as plain text for now.
enum DocumentText {
    enum Kind: Equatable {
        case paragraph
        case heading
        case bullet
        case number(Int)
        case check(done: Bool)
    }

    struct Line: Equatable, Identifiable {
        var id: Int
        var kind: Kind
        var text: String
    }

    private enum ListKind { case bullets, numbers, checklist }

    /// `<h3>Rules</h3><ul class="checklist"><li data-checked="true">Milk</li></ul>`
    /// → [heading "Rules", check(done) "Milk"]
    static func lines(_ html: String) -> [Line] {
        var lines: [Line] = []
        var text = ""
        var kind = Kind.paragraph
        var lists: [(kind: ListKind, count: Int)] = []

        func flush() {
            let words = text.split(whereSeparator: \.isWhitespace).joined(separator: " ")
            if !words.isEmpty { lines.append(Line(id: lines.count, kind: kind, text: words)) }
            text = ""
            kind = .paragraph
        }

        let tag = /<(\/?)([a-zA-Z0-9]+)([^>]*)>/
        var rest = Substring(html)
        while let match = rest.firstMatch(of: tag) {
            text += unescape(String(rest[..<match.range.lowerBound]))
            rest = rest[match.range.upperBound...]
            let closing = !match.output.1.isEmpty
            let name = match.output.2.lowercased()
            let attributes = String(match.output.3)
            switch (name, closing) {
            case ("ul", false):
                flush()
                lists.append((attributes.contains("checklist") ? .checklist : .bullets, 0))
            case ("ol", false):
                flush()
                lists.append((.numbers, 0))
            case ("ul", true), ("ol", true):
                flush()
                _ = lists.popLast()
            case ("li", false):
                flush()
                if let last = lists.indices.last {
                    lists[last].count += 1
                    switch lists[last].kind {
                    case .bullets: kind = .bullet
                    case .numbers: kind = .number(lists[last].count)
                    case .checklist: kind = .check(done: attributes.contains("data-checked=\"true\""))
                    }
                } else {
                    kind = .bullet
                }
            case ("h2", false), ("h3", false), ("h4", false):
                flush()
                kind = .heading
            case ("br", _):
                let keep = kind
                flush()
                kind = keep
            case ("p", _), ("div", _), ("blockquote", _), ("tr", _), ("li", true), ("h2", true), ("h3", true),
                 ("h4", true), ("pre", _), ("hr", _):
                flush()
            case ("td", _), ("th", _):
                text += " "
            default:
                break
            }
        }
        text += unescape(String(rest))
        flush()
        return lines
    }

    /// The first few lines as one piece of text, for a card.
    static func preview(_ html: String, lines count: Int = 3) -> String {
        lines(html).prefix(count).map(\.text).joined(separator: "\n")
    }

    private static func unescape(_ text: String) -> String {
        guard text.contains("&") else { return text }
        var out = text
        for (entity, character) in [("&lt;", "<"), ("&gt;", ">"), ("&quot;", "\""), ("&#39;", "'"), ("&#x27;", "'"),
                                    ("&nbsp;", " "), ("&amp;", "&")] {
            out = out.replacingOccurrences(of: entity, with: character)
        }
        return out
    }
}
