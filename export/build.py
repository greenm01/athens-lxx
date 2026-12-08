"""Export the Athens transcription as USFM 3.0 and TEI P5 files, one per book."""

import argparse
import hashlib
import re
import shutil
import tempfile
from pathlib import Path
from xml.sax.saxutils import escape, quoteattr

ROOT = Path(__file__).resolve().parents[1]
REPO = "https://github.com/greenm01/athens-lxx"
REF = re.compile(r"([1-4A-Z]{3}) (\d+):(\d+[a-z]?)")
HEADING = re.compile(r"\[\[(.+)\]\]")
TITLE = "Ἡ Παλαιὰ Διαθήκη κατὰ τοὺς Ἑβδομήκοντα"
VOLUMES = {
    "GEN": ("I", "https://books.google.com/books?id=rio7AAAAcAAJ"),
    "1SA": ("II", "https://commons.wikimedia.org/wiki/File:Η_Παλαιὰ_Διαθήκη_Τόμος_Β'.pdf"),
    "PSA": ("III", "https://commons.wikimedia.org/wiki/File:Η_Παλαιὰ_Διαθήκη_Τόμος_Γ'.pdf"),
    "TOB": ("IV", "https://commons.wikimedia.org/wiki/File:Η_Παλαιὰ_Διαθήκη_Τόμος_Δ'.pdf"),
}
NAMES = {
    "GEN": "Genesis", "EXO": "Exodus", "LEV": "Leviticus", "NUM": "Numbers",
    "DEU": "Deuteronomy", "JOS": "Joshua", "JDG": "Judges", "RUT": "Ruth",
    "1SA": "1 Kingdoms", "2SA": "2 Kingdoms", "1KI": "3 Kingdoms", "2KI": "4 Kingdoms",
    "1CH": "1 Chronicles", "2CH": "2 Chronicles", "EZR": "Ezra", "NEH": "Nehemiah",
    "ESG": "Esther", "JOB": "Job", "PSA": "Psalms", "ODA": "Odes", "PRO": "Proverbs",
    "ECC": "Ecclesiastes", "SNG": "Song of Songs", "ISA": "Isaiah", "JER": "Jeremiah",
    "LAM": "Lamentations", "EZK": "Ezekiel", "SUS": "Susanna", "DAG": "Daniel",
    "BEL": "Bel and the Dragon", "HOS": "Hosea", "AMO": "Amos", "MIC": "Micah",
    "JOL": "Joel", "OBA": "Obadiah", "JON": "Jonah", "NAM": "Nahum", "HAB": "Habakkuk",
    "ZEP": "Zephaniah", "HAG": "Haggai", "ZEC": "Zechariah", "MAL": "Malachi",
    "TOB": "Tobit", "JDT": "Judith", "1ES": "1 Esdras", "1MA": "1 Maccabees",
    "2MA": "2 Maccabees", "3MA": "3 Maccabees", "4MA": "4 Maccabees", "BAR": "Baruch",
    "LJE": "Epistle of Jeremiah", "WIS": "Wisdom of Solomon", "SIR": "Sirach",
}
REORDERED = {
    "PRO": "Athens prints chapter 30 inside chapter 24 and 31:1-9 before chapter 25. "
    "The chapters stand here in numerical order; the TEI files keep the printed order."
}


def read_edition():
    """Return the text digest and each book as (stem, code, volume, rows) in printed order.

    A row is (kind, chapter, verse, greek). Kind is prologue, title, heading or verse.
    """
    digest = hashlib.sha256()
    books = []
    volume = None
    for path in sorted((ROOT / "text").glob("*.txt")):
        data = path.read_bytes()
        digest.update(path.name.encode() + b"\0" + data + b"\0")
        rows = []
        codes = set()
        for line in data.decode("utf-8").splitlines():
            ref, greek = line.split("\t")
            code, chapter, verse = REF.fullmatch(ref).groups()
            codes.add(code)
            heading = HEADING.fullmatch(greek)
            if heading:
                kind, greek = "heading", heading[1]
            elif chapter == "0":
                kind = "prologue"
            elif verse == "0":
                kind = "title"
            else:
                kind = "verse"
            rows.append((kind, chapter, verse, greek))
        if len(codes) != 1:
            raise ValueError(f"{path.name}: expected one book, found {sorted(codes)}")
        volume = VOLUMES.get(code, volume)
        books.append((path.stem, code, volume, rows))
    return digest.hexdigest(), books


def usfm(code, volume, rows, digest):
    out = [
        f"\\id {code} Athens Septuagint, 1843–1850",
        "\\usfm 3.0",
        "\\ide UTF-8",
        f"\\rem {TITLE}. Athens, 1843–1850, volume {volume[0]}. {volume[1]}",
        f"\\rem Transcription: {REPO}. Public domain; CC0 1.0.",
        f"\\rem Text SHA-256: {digest}",
    ]
    if code in REORDERED:
        out.append(f"\\rem {REORDERED[code]}")
    out += [f"\\h {NAMES[code]}", f"\\toc1 {NAMES[code]}", f"\\toc2 {NAMES[code]}",
            f"\\toc3 {code}"]
    chapter = None
    paragraph = False
    for kind, c, v, greek in sorted(rows, key=lambda row: int(row[1])):
        if kind == "prologue":
            out.append(f"\\ip {greek}")
            continue
        if c != chapter:
            chapter, paragraph = c, False
            out.append(f"\\c {c}")
        if kind == "title":
            out.append(f"\\d {greek}")
        elif kind == "heading":
            out.append(f"\\s1 {greek}")
            paragraph = False
        else:
            if not paragraph:
                out.append("\\p")
                paragraph = True
            out.append(f"\\v {v} {greek}")
    return "\n".join(out) + "\n"


def tei(code, volume, rows, digest):
    name = escape(NAMES[code])
    out = [
        '<?xml version="1.0" encoding="UTF-8"?>',
        '<TEI xmlns="http://www.tei-c.org/ns/1.0" xml:lang="en">',
        "  <teiHeader>",
        "    <fileDesc>",
        "      <titleStmt>",
        f"        <title>{name}: the Athens Septuagint, 1843–1850</title>",
        "      </titleStmt>",
        "      <publicationStmt>",
        "        <publisher>athens-lxx</publisher>",
        f"        <idno type=\"URI\">{REPO}</idno>",
        f"        <idno type=\"SHA-256\">{digest}</idno>",
        "        <availability>",
        '          <licence target="https://creativecommons.org/publicdomain/zero/1.0/">'
        "The Greek text is in the public domain. The transcription is dedicated to the "
        "public domain under CC0 1.0.</licence>",
        "        </availability>",
        "      </publicationStmt>",
        "      <sourceDesc>",
        f'        <bibl><title xml:lang="grc">{TITLE}</title>, '
        f'<biblScope unit="volume">{volume[0]}</biblScope>. <pubPlace>Athens</pubPlace>, '
        f'<date from="1843" to="1850">1843–1850</date>. '
        f"<ref target={quoteattr(volume[1])}>Scan</ref></bibl>",
        "      </sourceDesc>",
        "    </fileDesc>",
        "    <encodingDesc>",
        "      <editorialDecl>",
        "        <p>The text follows the printed order and verse numbers. Where Sirach "
        "repeats verse numbers, the second set carries a letter, as in 30:16b. A chapter "
        'printed in two parts is two <gi>div</gi> elements marked <att>part</att>. The '
        f'<ref target="{REPO}/tree/main/notes">transcription notes</ref> record '
        "supplied verse numbers and damaged print.</p>",
        "      </editorialDecl>",
        "      <refsDecl>",
        '        <cRefPattern matchPattern="(\\S+) (\\d+):(\\d+[a-z]?)" '
        "replacementPattern=\"#xpath(//div[@n='$1']/div[@n='$2']/*[@n='$3'])\"/>",
        "      </refsDecl>",
        "    </encodingDesc>",
        "  </teiHeader>",
        '  <text xml:lang="grc">',
        "    <body>",
        f'      <div type="book" n="{code}">',
    ]
    groups = []
    for row in rows:
        if not groups or groups[-1][0] != row[1]:
            groups.append((row[1], []))
        groups[-1][1].append(row)
    counts = {c: sum(g[0] == c for g in groups) for c, _ in groups}
    seen = {}
    for c, group in groups:
        seen[c] = seen.get(c, 0) + 1
        kind = "prologue" if c == "0" else "chapter"
        part = ""
        if counts[c] > 1:
            part = ' part="{}"'.format(
                "I" if seen[c] == 1 else "F" if seen[c] == counts[c] else "M")
        out.append(f'        <div type="{kind}" n="{c}"{part}>')
        for row_kind, _, v, greek in group:
            greek = escape(greek)
            if row_kind == "title":
                out.append(f'          <head n="{v}">{greek}</head>')
            elif row_kind == "heading":
                out.append(f'          <label type="heading">{greek}</label>')
            else:
                out.append(f'          <ab type="verse" n="{v}">{greek}</ab>')
        out.append("        </div>")
    out += ["      </div>", "    </body>", "  </text>", "</TEI>"]
    return "\n".join(out) + "\n"


def export(target):
    digest, books = read_edition()
    for folder in ("usfm", "tei"):
        (target / folder).mkdir(parents=True)
    for stem, code, volume, rows in books:
        (target / "usfm" / f"{stem}.usfm").write_text(
            usfm(code, volume, rows, digest), encoding="utf-8")
        (target / "tei" / f"{stem}.xml").write_text(
            tei(code, volume, rows, digest), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, nargs="?", default=ROOT / "build")
    out = parser.parse_args().output.resolve()
    out.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=out) as tmp:
        export(Path(tmp))
        for folder in ("usfm", "tei"):
            shutil.rmtree(out / folder, ignore_errors=True)
            (Path(tmp) / folder).replace(out / folder)


if __name__ == "__main__":
    main()
