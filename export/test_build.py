"""Read the exported USFM and TEI back and compare them with the transcription."""

import tempfile
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

from build import ROOT, export

NS = {"t": "http://www.tei-c.org/ns/1.0"}


def source():
    books = {}
    for path in sorted((ROOT / "text").glob("*.txt")):
        books[path.stem] = [
            line.split("\t") for line in path.read_text(encoding="utf-8").splitlines()
        ]
    return books


def usfm_rows(text):
    """Return (ref, greek) pairs, giving headings the ref of the verse that follows."""
    rows, code, chapter, pending = [], None, None, []
    for line in text.splitlines():
        marker, _, rest = line.partition(" ")
        if marker == "\\id":
            code = rest.split()[0]
        elif marker == "\\ip":
            rows.append((f"{code} 0:1", rest))
        elif marker == "\\c":
            chapter = rest
        elif marker == "\\d":
            rows.append((f"{code} {chapter}:0", rest))
        elif marker == "\\s1":
            pending.append(f"[[{rest}]]")
        elif marker == "\\v":
            verse, greek = rest.split(" ", 1)
            ref = f"{code} {chapter}:{verse}"
            rows += [(ref, heading) for heading in pending] + [(ref, greek)]
            pending = []
    return rows


def tei_rows(root):
    rows = []
    book = root.find(".//t:div[@type='book']", NS)
    code = book.get("n")
    for div in book:
        pending = []
        for el in div:
            tag = el.tag.split("}")[1]
            if tag == "label":
                pending.append(f"[[{el.text}]]")
                continue
            ref = f"{code} {div.get('n')}:{el.get('n')}"
            rows += [(ref, heading) for heading in pending] + [(ref, el.text)]
            pending = []
    return rows


class Export(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.out = Path(cls.tmp.name)
        export(cls.out)
        cls.books = source()

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_tei_keeps_every_line_in_printed_order(self):
        for stem, rows in self.books.items():
            root = ET.parse(self.out / "tei" / f"{stem}.xml").getroot()
            self.assertEqual(tei_rows(root), [tuple(row) for row in rows], stem)

    def test_usfm_keeps_every_line_and_orders_chapters(self):
        moved = []
        for stem, rows in self.books.items():
            text = (self.out / "usfm" / f"{stem}.usfm").read_text(encoding="utf-8")
            chapter = lambda row: int(row[0].split(" ")[1].split(":")[0])
            expected = sorted((tuple(row) for row in rows), key=chapter)
            self.assertEqual(usfm_rows(text), expected, stem)
            if expected != [tuple(row) for row in rows]:
                moved.append(stem)
        self.assertEqual(moved, ["22-PRO"])

    def test_printed_features(self):
        tei = (self.out / "tei" / "22-PRO.xml").read_text(encoding="utf-8")
        parts = [
            line.strip()
            for line in tei.splitlines()
            if 'part="' in line
        ]
        self.assertEqual(
            parts,
            [
                '<div type="chapter" n="24" part="I">',
                '<div type="chapter" n="30" part="I">',
                '<div type="chapter" n="24" part="F">',
                '<div type="chapter" n="30" part="F">',
                '<div type="chapter" n="31" part="I">',
                '<div type="chapter" n="31" part="F">',
            ],
        )
        sirach = (self.out / "usfm" / "54-SIR.usfm").read_text(encoding="utf-8")
        self.assertIn("\\ip ΠΟΛΛΩΝ καὶ μεγάλων", sirach)
        self.assertIn("\\c 30\n\\s1 Περὶ τέκνων.\n\\p\n\\v 1 ", sirach)
        self.assertIn("\\s1 Περὶ δούλων.\n\\p\n\\v 24b ", sirach)
        odes = (self.out / "usfm" / "21a-ODA.usfm").read_text(encoding="utf-8")
        self.assertIn("\\c 1\n\\d ΩΔΗ Μωυσέως ἐν τῇ ἐξόδῳ.\n\\p\n\\v 1 ", odes)

    def test_headers_name_book_volume_and_text(self):
        for stem, volume in (("01-GEN", "I"), ("20-JOB", "II"), ("21a-ODA", "III"),
                             ("54-SIR", "IV")):
            root = ET.parse(self.out / "tei" / f"{stem}.xml").getroot()
            self.assertEqual(root.find(".//t:biblScope", NS).text, volume, stem)
            usfm = (self.out / "usfm" / f"{stem}.usfm").read_text(encoding="utf-8")
            self.assertIn(f"volume {volume}.", usfm, stem)
        digest = root.find(".//t:idno[@type='SHA-256']", NS).text
        self.assertRegex(digest, "^[0-9a-f]{64}$")
        self.assertIn(f"\\rem Text SHA-256: {digest}\n", usfm)
        self.assertEqual(len(list((self.out / "usfm").iterdir())), 53)


if __name__ == "__main__":
    unittest.main()
