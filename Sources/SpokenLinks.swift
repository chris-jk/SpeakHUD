import Foundation

/// What the voice says for a web address: only its site ("github.com"), never the
/// scheme, path or query (Chris, 12-02: "don't let it speak out these long URLs").
/// The HUD still shows and links the whole address; only the spoken copy changes, and
/// `map` turns a range the synthesizer reports back into the shown text's coordinates,
/// so the word highlight stays on the right words (a whole address lights as one).
struct SpokenLinks {
    let spoken: String
    /// (spoken start, spoken length, shown start, shown length), UTF-16, in order.
    private let swaps: [(Int, Int, Int, Int)]

    private static let detector = try? NSDataDetector(types: NSTextCheckingResult.CheckingType.link.rawValue)

    init(_ text: String) {
        let ns = text as NSString
        var out = "", swaps: [(Int, Int, Int, Int)] = [], pos = 0, at = 0
        Self.detector?.enumerateMatches(in: text, range: NSRange(location: 0, length: ns.length)) { m, _, _ in
            guard let m = m, let url = m.url, let say = Self.site(of: ns.substring(with: m.range), url: url) else { return }
            let before = ns.substring(with: NSRange(location: pos, length: m.range.location - pos))
            out += before
            at += (before as NSString).length
            swaps.append((at, (say as NSString).length, m.range.location, m.range.length))
            out += say
            at += (say as NSString).length
            pos = m.range.location + m.range.length
        }
        out += ns.substring(from: pos)
        spoken = out
        self.swaps = swaps
    }

    /// The site to say for a matched address, or nil to leave it as written: an email,
    /// or a bare "example.com" that is already short.
    static func site(of written: String, url: URL) -> String? {
        guard let scheme = url.scheme?.lowercased(), scheme == "http" || scheme == "https",
              var host = url.host?.lowercased(), !host.isEmpty else { return nil }
        if host.hasPrefix("www.") { host.removeFirst(4) }
        return written.lowercased() == host ? nil : host
    }

    /// A spoken range, back in the shown text.
    func map(_ r: NSRange) -> NSRange {
        let start = shown(r.location, end: false), end = shown(r.location + r.length, end: true)
        return NSRange(location: start, length: max(0, end - start))
    }

    private func shown(_ i: Int, end: Bool) -> Int {
        var shift = 0
        for (s, sl, o, ol) in swaps {
            if i < s || (end && i == s) { break }
            if i < s + sl || (end && i == s + sl) { return end ? o + ol : o }
            shift = (o + ol) - (s + sl)
        }
        return i + shift
    }
}
