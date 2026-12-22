---
name: analyse
description: Startet eine komplette neue RisikoWerk-Analyse mit Agenten – Kurse laden, 4 Fach-Abteilungen recherchieren parallel (Aktien & ETFs, Krypto, Immobilien, Anleihen & Gold), 2 Skeptiker prüfen, dann rechnen, prüfen, Dashboard ansehen, Recherche + Tagebuch committen und dem Nutzer in Bildern berichten. Benutzen, wenn der Nutzer "/analyse", "neue Analyse" oder "alles neu recherchieren" sagt.
---

# /analyse – komplette RisikoWerk-Analyse (Playbook für die Chef-Sitzung)

You are the **lead ("Chef-Agent")**. Work in `c:\Users\webra\Documents\risikowerk` (Git Bash, Python 3.14 + numpy).
There is **no API key**: Python never calls an LLM. The "agents" are Claude Code subagents that YOU launch with the
Agent tool. The user is a German maintenance technician, not a finance person → talk to him in plain German, with pictures
(emoji diagrams), few words.

## Fixed rules (apply to you and to every agent)

- **Analysis, not financial advice.** Every report ends with: "Analyse, keine Anlageberatung, keine Garantie."
- **Privacy:** never put personal data (name, e-mail, city, employer, amounts the user owns, file paths with the user name)
  into a search query, URL, header or payload. Queries contain only market terms (e.g. `EZB Zinsentscheid Dezember 2026`).
- **Sources:** every claim needs a source with title, URL and date (`YYYY-MM-DD`). Never invent numbers, quotes or dates.
  If something cannot be verified: leave it out or say "unklar". `stimmung` cautiously, 0 when unclear.
- **Search fallback:** WebSearch may fail or return nothing. Then use Bing News RSS via curl and open the originals with WebFetch:
  `curl -s -A "Mozilla/5.0" "https://www.bing.com/news/search?q=EZB+Zinsentscheid&format=rss" | head -c 20000`
  (URL-encode the query, `+` for spaces). Cite the **original article**, not the Bing link.
- **Live log:** every agent logs its steps so the user can watch `agenten/zentrale.html`:
  `python agenten/log.py "<Agent>" "<Rolle>" <start|schritt|quelle|pruefung|warnung|fehler|fertig> "<kurzer deutscher Text>" [url]`
- Do not edit Python code, `profil.json` or `universum.json` during /analyse. Agents write **only** their `recherche/*.json`.

## Step 0 – remember the old state (for the comparison at the end)

```bash
cd /c/Users/webra/Documents/risikowerk
python agenten/log.py "Chef-Agent" "Leitung" start "/analyse gestartet: Kurse, 4 Fach-Abteilungen, Skeptiker, Rechnen"
mkdir -p "$TEMP/rw_analyse" && cp ausgabe/empfehlung.json "$TEMP/rw_analyse/empfehlung_vorher.json" 2>/dev/null
tail -n 2 lernen/tagebuch.jsonl > "$TEMP/rw_analyse/tagebuch_vorher.jsonl"
date +%F    # = HEUTE, use it in all prompts
```
(The diary keeps one entry per day – a run today replaces today's entry, so save it **before** step a.)

## Step a – fresh prices and department rankings

```bash
python start.py
```
Must end with `FERTIG`. Then read `ausgabe/abteilungen.json`: for each department `abteilungen[i].je_klasse[<klasse>]`
holds the top 3 (ticker, name, score, staerken, abzuege) – only assets an EU private investor can buy (`kaufbar_eu` in
universum.json). `abteilungen[i].vergleich[<klasse>]` lists the non-buyable ones (mostly US funds without PRIIPs-KID):
comparison only, they are never recommended. If the run printed `OFFLINE-MODUS`, stop and tell the user
(no internet → no research possible).

## Step b – 4 department research agents IN PARALLEL

Send **one message with 4 Agent calls** (subagent_type `general-purpose`). Departments:

| Agent name | Abteilung | Files it writes | Top 3 from abteilungen.json |
|---|---|---|---|
| Abteilung-Aktien | Aktien & ETFs | `recherche/aktien.json` | `je_klasse.aktien` |
| Abteilung-Krypto | Krypto | `recherche/krypto.json` | `je_klasse.krypto` |
| Abteilung-Immobilien | Immobilien | `recherche/immobilien.json` | `je_klasse.immobilien` |
| Abteilung-Anleihen-Gold | Anleihen & Gold | `recherche/anleihen.json` + `recherche/gold.json` | `je_klasse.anleihen`, `je_klasse.gold` |

Fill the template (replace every `{…}`; paste the top 3 as a short list "TICKER – Name – Score – Stärken – Abzüge";
keep the `{NUR_ANLEIHEN: …}` paragraph (without the braces) only for Abteilung-Anleihen-Gold, delete it for the others):

```text
You are "{AGENT_NAME}", the research department "{ABTEILUNG}" of RisikoWerk (folder c:\Users\webra\Documents\risikowerk,
Git Bash on Windows). Today is {HEUTE}. Goal: current, sourced market research for the class(es) {KLASSEN}, written to
{DATEIEN}. You write ONLY these file(s); do not touch any other file.

Read first: the existing file(s) {DATEIEN} (keep what is still true and sourced, refresh the rest), the schema in
ARCHITEKTUR.md ("Recherche-Schema"), and universum.json (only tickers of class {KLASSEN} may appear in "anlagen").

Your top 3 by score (computed by Python from prices – do NOT change scores):
{TOP3_LISTE}
Research these 3 in depth (news of the last 4 weeks, risks, chances, costs/structure of the fund), plus the macro topics
that drive the class (rates, inflation, currency, regulation, ...). Other tickers of the class: short entry only if you have a source.
All 3 are buyable for EU private investors. Tickers with "kaufbar_eu": false in universum.json (US funds without PRIIPs-KID)
are comparison only: never tip them (such a tip never counts).
{NUR_ANLEIHEN: For every EUR bond ETF of class anleihen whose issuer page shows the current yield to maturity
("Durchschnittliche Endfälligkeitsrendite" / "Rendite bis Fälligkeit"), add to its "anlagen" entry
  "rendite_bis_faelligkeit": {"wert": <percent, e.g. 3.43>, "stand": "<as-of date on the page, YYYY-MM-DD>", "quelle_url": "<issuer page>"}
Read the number yourself on the issuer page (never estimate). NOT for funds traded in USD and NOT for currency-hedged funds
(e.g. "EUR Hedged": the shown yield ignores the hedging cost). In the live run RisikoWerk compares this yield with today's
safe rate (3M Euribor) instead of the backward-looking return; it is ignored if older than 45 days, outside 0–15 % or not
skeptic-checked. The time machine never uses it.}

Source rules: every statement needs a source with "titel", "url", "datum" (YYYY-MM-DD, publication date). Never invent numbers,
quotes or dates; if unsure leave it out. Prefer primary sources (central banks, issuers, statistics offices, regulators) and
reputable media. WebSearch may fail: then use Bing News RSS
  curl -s -A "Mozilla/5.0" "https://www.bing.com/news/search?q=<url-encoded query>&format=rss"
and open the original article with WebFetch; cite the original URL. Search queries contain market terms only – never personal data.
"stimmung" per ticker: -2..+2, cautious, 0 if unclear. Write in simple German (the reader is not a finance expert).

Log every step for the live view (German, short):
  python agenten/log.py "{AGENT_NAME}" "{ABTEILUNG}" start "Recherche gestartet"
  python agenten/log.py "{AGENT_NAME}" "{ABTEILUNG}" quelle "<what it says>" "<url>"      (for each important source)
  python agenten/log.py "{AGENT_NAME}" "{ABTEILUNG}" fertig "<n> Quellen, Tipp: <TICKER> (<vertrauen>/5)"
Use status "warnung" if a search fails, "fehler" if you cannot finish.

Write each file as UTF-8 JSON exactly in this form:
{
  "klasse": "<klasse>", "stand": "{HEUTE}",
  "zusammenfassung": "2-4 Sätze Marktlage",
  "makro": [{"thema": "...", "einschaetzung": "... (mit Zahlen nur aus Quellen)", "wirkung": -1|0|1}],
  "anlagen": [{"ticker": "<exactly as in universum.json>", "stimmung": -2..2, "begruendung": "...",
               "risiken": ["..."], "chancen": ["..."],
               "rendite_bis_faelligkeit": {"wert": 3.43, "stand": "YYYY-MM-DD", "quelle_url": "https://..."}}],
  (rendite_bis_faelligkeit: optional, only EUR bond ETFs – see above; leave it out everywhere else)
  "quellen": [{"titel": "...", "url": "https://...", "datum": "YYYY-MM-DD"}],
  "abteilungs_empfehlung": {"ticker": "<one ticker of THIS class, normally one of your top 3>",
                            "begruendung": "why this one (numbers + research, 2-4 Sätze; NO RisikoWerk scores/points – they go stale, the dashboard shows the live ones)",
                            "vertrauen": <integer 1-5>, "gegenargumente": ["...", "..."]},
  "geprueft_von_skeptiker": false,
  "skeptiker_notizen": ""
}
(For "Anleihen & Gold": one file per class, each with its own abteilungs_empfehlung from its own class.)
"vertrauen": 1 = Bauchgefühl, 3 = solide Gründe, 5 = sehr klare Lage mit mehreren unabhängigen Quellen.
The tip only matters as a tie-breaker (two candidates of the same class within 1 score point) – be honest, not bold.

Validate before you finish:
  python -c "import json,sys; [json.load(open(f,encoding='utf-8')) for f in sys.argv[1:]]; print('JSON ok')" {DATEIEN}
  python -c "import bewertung as b; r=b.lade_recherche('<klasse>'); print(r['abteilungs_empfehlung']); print(r['warnungen'])"
Expected warnings now: only "nicht vom Skeptiker geprüft ..." and "Abteilungs-Empfehlung zählt erst nach Skeptiker-Prüfung".
Any "ignoriert" warning = fix it.
Report back (short): tip + vertrauen, number of sources, the 3 most important findings, anything you could not verify.
```

Wait for all 4. If one failed, relaunch only that one (same template).

## Step c – 2 skeptics IN PARALLEL (adversarial check)

One message, 2 Agent calls. Split: **Skeptiker-1** → `aktien.json`, `krypto.json`; **Skeptiker-2** → `immobilien.json`,
`anleihen.json`, `gold.json`.

```text
You are "{SKEPTIKER}", fact checker ("Faktenprüfer") of RisikoWerk (c:\Users\webra\Documents\risikowerk, Git Bash).
Today is {HEUTE}. Check these research files adversarially: {DATEIEN}. Assume every claim is wrong until a source proves it.
You may edit ONLY these files.

Checklist (for each file):
1. Every number/claim in zusammenfassung, makro, anlagen, abteilungs_empfehlung is backed by a listed source. Open the
   important sources with WebFetch (at least the ones behind numbers, rate decisions and the tip). Number not in the source
   or different → correct it to the source or delete the claim.
2. Dates: every source has its real publication date (YYYY-MM-DD), none in the future, the key ones not older than ~4 weeks.
   "stand" = {HEUTE}.
3. No invented or dead URLs, no Bing/Google redirect links (original article instead). Paywalled: keep only if the claim is
   confirmed elsewhere.
4. "stimmung": cautious and consistent with the text (+2/-2 only with several strong, independent sources; unclear → 0).
5. Tickers exist in universum.json and belong to the file's class.
6. rendite_bis_faelligkeit (anleihen only): open each quelle_url and check "wert" and "stand" against the issuer page;
   remove the field if it does not match, if the fund trades in USD or is currency-hedged, or if it is older than 45 days.
7. abteilungs_empfehlung: ticker of this class and buyable in the EU ("kaufbar_eu": true in universum.json); begruendung matches the numbers in ausgabe/abteilungen.json and the sources;
   no RisikoWerk score/Teil-Note numbers quoted in begruendung/gegenargumente (they change with every rule/data change) – use ranks ("vor X") or market facts instead;
   gegenargumente are real and not trivial; "vertrauen" not inflated (lower it if the case is thin). If the tip is not
   defensible, replace it by a better one of the class or remove the field.
8. Simple German, no advice wording ("kaufen!"), no personal data anywhere.
9. Contradictions between files (e.g. different rate numbers in aktien vs. anleihen) → align to the primary source.
Then set "geprueft_von_skeptiker": true and write "skeptiker_notizen" (what you checked, what you changed, what stays unsure).
If a file cannot be made trustworthy, leave geprueft_von_skeptiker false and explain why in skeptiker_notizen.

Log: python agenten/log.py "{SKEPTIKER}" "Faktenprüfer" pruefung "<file>: <n> Quellen geprüft, <m> korrigiert" ["<url>"]
     ... and at the end status "fertig".
Validate: python -c "import bewertung as b; [print(k, b.lade_recherche(k)['warnungen']) for k in <your classes>]"
→ no "ignoriert", no "ohne Datum", no "nicht vom Skeptiker geprüft", no "in der EU meist nicht kaufbar".
Report back: per file what was corrected or removed, and the final tip + vertrauen.
```

## Step d – compute, check, look

```bash
python -m unittest discover -s tests          # must be OK
python start.py                               # must end with FERTIG
python - <<'EOF'
import json
e = json.load(open("ausgabe/empfehlung.json", encoding="utf-8"))
p = json.load(open("profil.json", encoding="utf-8"))
b = json.load(open("ausgabe/bewertung.json", encoding="utf-8"))
r = e["empfehlungen"]
assert len(r) == 3, "nicht genau 3 Empfehlungen"
assert len({x["klasse"] for x in r}) == 3, "nicht 3 verschiedene Klassen"
assert sum(x["anteil_prozent"] for x in r) == 100, "Summe nicht 100 %"
assert all(x.get("kaufbar_eu", True) for x in r), "nicht kaufbare Anlage empfohlen"
for x in r:
    assert x["anteil_prozent"] <= b["anlagen"][x["ticker"]]["max_anteil"], f"Obergrenze verletzt: {x['ticker']}"
    assert x["anteil_prozent"] <= p["max_anteil_klasse"][x["klasse"]], f"Klassen-Grenze verletzt: {x['ticker']}"
for k, v in b["recherche"].items():
    print(k, "geprüft" if v["geprueft_von_skeptiker"] else "NICHT geprüft", (v.get("abteilungs_empfehlung") or {}).get("ticker"), v["warnungen"])
print("Gleichstand-Regel:", e.get("gleichstand_regel") or "nicht angewendet")
print("OK:", [(x["ticker"], x["anteil_prozent"]) for x in r])
EOF
```
Screenshot (headless Chrome) and **look at it** with the Read tool:
```bash
mkdir -p /c/Users/webra/AppData/Local/Temp/rw_shots
"/c/Program Files/Google/Chrome/Application/chrome.exe" --headless=new --disable-gpu --hide-scrollbars --user-data-dir="C:/Users/webra/AppData/Local/Temp/rw_chrome6" --window-size=1440,6000 --screenshot="C:/Users/webra/AppData/Local/Temp/rw_shots/analyse_$(date +%F).png" "file:///C:/Users/webra/Documents/risikowerk/ausgabe/bericht.html"
```
Close-up of one area (e.g. Abteilungen, ~1480 px from the top): write a small HTML file with
`<iframe src='file:///C:/Users/webra/Documents/risikowerk/ausgabe/bericht.html' style='position:absolute;top:-1480px;left:0;width:1440px;height:20000px;border:0'>`
inside `<body style='margin:0;overflow:hidden'>` and screenshot that file with `--window-size=1440,1300`.
Check: Abteilungs-Karten show the tips with stars, "IM PAKET" badges, the EU "kaufbar" badges and the grey
"Zum Vergleich" row (US funds), no overlapping text, no "OFFLINE" band.
Any red flag (test failure, invariant error, broken layout) → fix the cause or report it; never hide it.

## Step e – commit

```bash
git add recherche/*.json lernen/tagebuch.jsonl
git commit -m "Analyse $(date +%F): frische Recherche (4 Fach-Abteilungen, Skeptiker geprüft) + Tagebuch"
```
German message; add the attribution trailer your session requires. Commit only these files. Push only if the user asks.

## Step f – report to the user (German, pictures, few words)

Compare with `$TEMP/rw_analyse/empfehlung_vorher.json` / `tagebuch_vorher.jsonl`. Template:

```text
🧭 Neue Analyse vom {DATUM}

🥧 Dein Paket (10.000 € Beispiel)
  📈 IWDA.AS  ████████████████░░░░  40 %   (vorher 40 %)
  🛡️ EXHE.DE  ████████████████░░░░  40 %   (vorher 40 %)
  🥇 4GLD.DE  ████████░░░░░░░░░░░░  20 %   (vorher 20 %)

🏢 Abteilungen – Tipp (Vertrauen)
  📈 Aktien & ETFs   IWDA.AS ★★★★☆  ✔ im Paket
  ₿  Krypto          BTC-USD ★★☆☆☆  ✖
  🏠 Immobilien      IQQ6.DE ★★★☆☆  ✖
  🛡️🥇 Anleihen & Gold  EXHE.DE ★★★☆☆ / 4GLD.DE ★★★☆☆  ✔
  ⚖️ Gleichstand-Regel: nicht gebraucht | angewendet: X statt Y (0,2 Punkte)

🔄 Was hat sich geändert? (gegenüber {DATUM_VORHER})
  ➕ … ➖ … ↔️ unverändert …
📰 Wichtigste Nachricht je Markt: 1 Zeile mit Quelle
🧪 Tests: N grün · 📊 Bericht: ausgabe/bericht.html
⚠️ Analyse, keine Anlageberatung, keine Garantie.
```
Finish with `python agenten/log.py "Chef-Agent" "Leitung" fertig "/analyse fertig: <3 Ticker + Anteile>"`.
