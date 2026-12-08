"""Compare another edition's USFM with the Athens text to find likely OCR errors.

forms: list the witness's word forms that never occur in Athens.
align: compare the witness with Athens verse by verse and list every difference.
vote: compare several editions with Athens and with each other, and list only the words
      where they disagree, naming the edition that stands alone.
"""

import argparse
import csv
import importlib.util
import re
import sys
import unicodedata
from collections import Counter, defaultdict
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


interlinear = load("athens_interlinear", ROOT / "interlinear/build.py")
export = load("athens_export", ROOT / "export/build.py")

NOTE = re.compile(r"\\(f|fe|x|ef|ex)\s.*?\\\1\*", re.S)
ATTRIBUTES = re.compile(r"\|[^\\|]*(?=\\\+?\w+\*)")
MARKER = re.compile(r"\\(\+?[a-z]+\d*)(\*?)\s?")
# Paragraph markers whose text is not scripture: identification, headings, introductions.
SKIP = re.compile(r"id|ide|usfm|h|toc\w*|rem|sts|mt[e]?\d*|ms\d*|mr|s\d*|sr|r|sp|cl|cd|"
                  r"i(?:mt|mte|s|o|q|li)\d*|ip|ipi|im|imi|ipq|imq|ipr|ib|iot|iex|ie")
# Paragraph markers that carry scripture: prose, poetry and lists.
PARAGRAPH = re.compile(r"p|m|po|pr|pc|pm[ocr]?|pi\d*|mi|nb|b|cls|ph\d*|q[rcad]?\d*|qm\d*|"
                       r"lh|li\d*|lf|lim\d*")
DROP = {"vp", "ca", "va", "fig"}  # character markers whose content is not scripture


def normalize(word):
    """Compose accents and spell every apostrophe as the koronis Athens uses."""
    word = unicodedata.normalize("NFC", word)
    return re.sub(f"[{interlinear.APOSTROPHES}]", "᾽", word)


def letters(word):
    """The word's base letters: no accents, breathings, iota subscripts or capitals."""
    decomposed = unicodedata.normalize("NFD", normalize(word).lower())
    return "".join(c for c in decomposed if c.isalpha())


def words(text):
    text = normalize(text)
    return [text[start:end] for start, end in interlinear.word_spans(text)]


def athens():
    """Return Athens lines keyed (ref, occurrence), without Sirach's printed section titles."""
    lines = {}
    _, books = export.read_edition()
    for _, code, _, rows in books:
        seen = Counter()
        for kind, chapter, verse, greek, _ in rows:
            if kind == "heading":
                continue
            ref = f"{code} {chapter}:{verse}"
            seen[ref] += 1
            lines[ref, seen[ref]] = " ".join(greek.split())
    return lines


def read_usfm(text):
    """Return a witness's lines keyed (ref, occurrence), in file order.

    Notes, headings and introductions are left out. A title (\\d) is verse 0. Introductory
    paragraphs (\\ip) before the first chapter are the prologue, 0:1, as for Sirach.
    """
    text = ATTRIBUTES.sub("", NOTE.sub(" ", text))
    lines, seen = {}, Counter()
    code, chapter, target, skipping, dropping = None, None, None, False, None
    pieces = MARKER.split(text)
    for i in range(0, len(pieces), 3):
        content = pieces[i]
        if i:
            name, closing = pieces[i - 2], pieces[i - 1]
            plain = name.lstrip("+")
            if closing:
                dropping = None if plain == dropping else dropping
            elif plain in DROP:
                dropping = plain
            elif plain == "id":
                code, chapter, target, skipping = content.split()[0], None, None, True
            elif plain in ("c", "v"):
                number, content = (content.split(None, 1) + ["", ""])[:2]
                if plain == "c":
                    chapter, target, skipping = number, None, False
                else:
                    target, skipping = f"{code} {chapter}:{number}", False
                    seen[target] += 1
            elif plain == "d" and chapter:
                target, skipping = f"{code} {chapter}:0", False
                seen[target] += 1
            elif plain == "ip" and chapter is None and code:
                if target != f"{code} 0:1":
                    target = f"{code} 0:1"
                    seen[target] += 1
                skipping = False
            elif SKIP.fullmatch(plain):
                skipping = True
            elif PARAGRAPH.fullmatch(plain):
                skipping = False
        if target and not skipping and not dropping and content:
            key = (target, seen[target])
            lines[key] = f"{lines.get(key, '')} {content}"
    return {key: " ".join(value.split()) for key, value in lines.items()}


def read_witness(paths):
    lines = {}
    for path in paths:
        lines.update(read_usfm(Path(path).read_text(encoding="utf-8")))
    return lines


def forms(witness, reference):
    """Rows of (kind, form, count, Athens spellings, sample refs) for forms Athens lacks.

    Kind is "unknown" when no Athens word matches even without accents, or "accents" when
    Athens has the letters with different accents or breathings.
    """
    known = set()
    spellings = defaultdict(Counter)
    for greek in reference.values():
        for word in words(greek):
            known.add(word.lower())
            spellings[letters(word)][word.lower()] += 1
    counts, refs = Counter(), defaultdict(list)
    for (ref, _), greek in witness.items():
        for word in words(greek):
            if word.lower() not in known:
                counts[word] += 1
                if len(refs[word]) < 3:
                    refs[word].append(ref)
    rows = []
    for word, count in counts.items():
        athens_spellings = [w for w, _ in spellings[letters(word)].most_common(3)]
        kind = "accents" if athens_spellings else "unknown"
        rows.append((kind, word, count, " ".join(athens_spellings), "; ".join(refs[word])))
    rows.sort(key=lambda row: (row[0] != "unknown", -row[2], row[1]))
    return rows


def opcodes(ours, theirs):
    return SequenceMatcher(None, [w.lower() for w in ours], [w.lower() for w in theirs],
                           autojunk=False).get_opcodes()


def align(witness, reference):
    """Rows of (ref, occurrence, kind, Athens words, witness words) for every difference.

    Kind is accents (same letters), replace, insert (witness only), delete (Athens only),
    missing (no witness line) or extra (no Athens line).
    """
    rows = []
    for key, greek in reference.items():
        if key not in witness:
            rows.append((*key, "missing", greek, ""))
            continue
        ours, theirs = words(greek), words(witness[key])
        for op, a1, a2, b1, b2 in opcodes(ours, theirs):
            if op == "equal":
                continue
            a, b = ours[a1:a2], theirs[b1:b2]
            if op == "replace" and [letters(w) for w in a] == [letters(w) for w in b]:
                op = "accents"
            rows.append((*key, op, " ".join(a), " ".join(b)))
    rows += [(*key, "extra", "", greek) for key, greek in witness.items() if key not in reference]
    return rows


def boundaries(codes):
    """Map Athens word positions to a witness's, before and after any words it inserts there."""

    def left(p):
        for op, a1, a2, b1, _ in codes:
            if op == "equal" and a1 <= p < a2:
                return b1 + p - a1
            if a1 == p:
                return b1
        return codes[-1][4] if codes else 0

    def right(p):
        found = 0
        for op, a1, a2, b1, b2 in codes:
            if op == "equal" and a1 < p <= a2:
                found = b1 + p - a1
            elif a2 == p and op != "equal":
                found = b2
        return found

    return left, right


def vote(editions, reference):
    """Rows of (ref, occurrence, verdict, kind, Athens reading, each edition's reading).

    Each edition is aligned with Athens word by word. Overlapping differences become one
    place, and each edition's reading there is compared. The verdict is lone:NAME when one
    edition differs and at least two others agree, or split. Kind is accents when the
    readings share their letters, or letters. Where all agree there is no row. An edition
    without the verse has no reading and no vote.
    """
    rows = []
    for key, greek in reference.items():
        ours = words(greek)
        present = {}
        for name, lines in editions.items():
            if key in lines:
                theirs = words(lines[key])
                present[name] = (theirs, opcodes(ours, theirs))
        spans = sorted((a1, a2) for _, codes in present.values()
                       for op, a1, a2, _, _ in codes if op != "equal")
        places = []
        for a1, a2 in spans:
            if places and a1 <= places[-1][1]:
                places[-1][1] = max(places[-1][1], a2)
            else:
                places.append([a1, a2])
        for start, end in places:
            readings = {"athens": ours[start:end]}
            for name, (theirs, codes) in present.items():
                left, right = boundaries(codes)
                readings[name] = theirs[left(start):right(end)]
            groups = Counter(tuple(w.lower() for w in reading) for reading in readings.values())
            if len(groups) == 1:
                continue
            (common, count), *_ = groups.most_common()
            alone = [name for name, reading in readings.items()
                     if tuple(w.lower() for w in reading) != common]
            verdict = f"lone:{alone[0]}" if len(alone) == 1 and count >= 2 else "split"
            spelled = {tuple(letters(w) for w in reading) for reading in readings.values()}
            kind = "accents" if len(spelled) == 1 else "letters"
            columns = [" ".join(readings[name]) if name in readings else "(no verse)"
                       for name in ("athens", *editions)]
            rows.append((*key, verdict, kind, *columns))
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    commands = parser.add_subparsers(dest="command", required=True)
    for name in ("forms", "align"):
        commands.add_parser(name).add_argument(
            "usfm", nargs="+", type=Path, help="the witness's USFM files")
    commands.add_parser("vote").add_argument(
        "--edition", nargs="+", action="append", required=True, metavar="NAME USFM",
        help="an edition's name and its USFM files; give at least two editions")
    args = parser.parse_args()
    if args.command == "vote":
        if len(args.edition) < 2 or any(len(e) < 2 for e in args.edition):
            parser.error("give at least two editions, each as --edition NAME FILE...")
        editions = {name: read_witness(files) for name, *files in args.edition}
        if "athens" in editions or len(editions) < len(args.edition):
            parser.error("edition names must be distinct and not athens")
        witness = {key: text for lines in editions.values() for key, text in lines.items()}
    else:
        witness = read_witness(args.usfm)
    reference = athens()
    books = {ref.split()[0] for ref, _ in witness}
    reference = {key: greek for key, greek in reference.items() if key[0].split()[0] in books}
    out = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    if args.command == "vote":
        out.writerow(("ref", "occurrence", "verdict", "kind", "athens", *editions))
        out.writerows(vote(editions, reference))
    elif args.command == "forms":
        out.writerow(("kind", "form", "count", "athens", "refs"))
        out.writerows(forms(witness, reference))
    else:
        out.writerow(("ref", "occurrence", "kind", "athens", "witness"))
        out.writerows(align(witness, reference))


if __name__ == "__main__":
    main()
