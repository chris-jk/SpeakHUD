import Foundation

let spokenLinksSuite = Suite("SpokenLinks") { t in
    let a = SpokenLinks("Open https://www.github.com/chris-jk/SpeakHUD/pull/12?x=1 now.")
    t.expectEqual(a.spoken, "Open github.com now.", "a long address is said as its site")
    let ns = "Open https://www.github.com/chris-jk/SpeakHUD/pull/12?x=1 now." as NSString
    let now = (a.spoken as NSString).range(of: "now")
    t.expectEqual(a.map(now), ns.range(of: "now"), "a word after the address highlights where it is shown")
    let site = (a.spoken as NSString).range(of: "github.com")
    t.expectEqual(a.map(site), ns.range(of: "https://www.github.com/chris-jk/SpeakHUD/pull/12?x=1"),
                  "the site lights the whole address")
    t.expectEqual(a.map(NSRange(location: 0, length: 4)), NSRange(location: 0, length: 4), "words before it are untouched")
    let b = SpokenLinks("See example.com and mail sam@example.com.")
    t.expectEqual(b.spoken, "See example.com and mail sam@example.com.", "bare sites and emails stay as written")
    let c = SpokenLinks("Two: https://a.org/x and http://b.net/y/z end")
    t.expectEqual(c.spoken, "Two: a.org and b.net end", "every address is shortened")
    t.expectEqual(c.map((c.spoken as NSString).range(of: "end")),
                  ("Two: https://a.org/x and http://b.net/y/z end" as NSString).range(of: "end"), "offsets add up past two")
    t.expectEqual(SpokenLinks("No links here.").spoken, "No links here.", "plain text is unchanged")
}
