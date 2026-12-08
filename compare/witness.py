"""Compare another edition's USFM with the Athens text to find likely OCR errors.

forms: list the witness's word forms that never occur in Athens.
align: compare the witness with Athens verse by verse and list every difference.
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


sys.path.insert(0, str(ROOT / "interlinear"))  # interlinear/build.py imports study_morphology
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
        matcher = SequenceMatcher(None, [w.lower() for w in ours], [w.lower() for w in theirs],
                                  autojunk=False)
        for op, a1, a2, b1, b2 in matcher.get_opcodes():
            if op == "equal":
                continue
            a, b = ours[a1:a2], theirs[b1:b2]
            if op == "replace" and [letters(w) for w in a] == [letters(w) for w in b]:
                op = "accents"
            rows.append((*key, op, " ".join(a), " ".join(b)))
    rows += [(*key, "extra", "", greek) for key, greek in witness.items() if key not in reference]
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("command", choices=("forms", "align"))
    parser.add_argument("usfm", nargs="+", type=Path, help="the witness's USFM files")
    args = parser.parse_args()
    witness, reference = read_witness(args.usfm), athens()
    books = {ref.split()[0] for ref, _ in witness}
    reference = {key: greek for key, greek in reference.items() if key[0].split()[0] in books}
    out = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    if args.command == "forms":
        out.writerow(("kind", "form", "count", "athens", "refs"))
        out.writerows(forms(witness, reference))
    else:
        out.writerow(("ref", "occurrence", "kind", "athens", "witness"))
        out.writerows(align(witness, reference))


if __name__ == "__main__":
    main()
