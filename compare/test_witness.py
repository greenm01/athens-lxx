"""Check the comparison tools on Athens itself and on a witness with planted OCR errors."""

import tempfile
import unicodedata
import unittest
from pathlib import Path

import witness as w


def planted():
    """Genesis 1:1-3 as an OCR draft might give it, with errors and USFM clutter."""
    text = w.athens()
    v1, v2, v3 = (text[f"GEN 1:{n}", 1] for n in (1, 2, 3))
    for line, word in ((v1, "ἀρχῇ"), (v1, " ὁ "), (v2, "ἀκατασκεύαστος"), (v2, "ἐπεφέρετο"), (v2, "ὕδατος"),
                       (v3, "εἶπεν"), (v3, " ὁ Θεός· "), (v3, "γενηθήτω")):
        assert word in line, word
    v1 = v1.replace("ἀρχῇ", "ἀρχὴ").replace(" ὁ ", " ο ")
    v1 = v1.replace("Θεὸς", "Θεὸς\\f + \\fr 1:1 \\ft Θεὸς] Κύριος B\\f*")
    v2 = v2.replace("ἀκατασκεύαστος", "ἀκατασκευαστος").replace("ἐπεφέρετο", "ἐπεφόρετο").replace(
        "ὕδατος", unicodedata.normalize("NFD", "ὕδατος"))
    v2 = v2.replace("ἀβύσσου· ", "ἀβύσσου·\n\\q2 ")
    v3 = v3.replace("εἶπεν", "εἶπευ").replace(" ὁ Θεός· ", " Θεός· δὴ ")
    v3 = v3.replace("γενηθήτω", '\\w γενηθήτω|lemma="γίνομαι"\\w*')
    return (
        "\\id GEN Field 1859\n\\h Genesis\n\\mt1 ΓΕΝΕΣΙΣ\n\\c 1\n\\s1 Κεφ. Α΄.\n\\q1\n"
        f"\\v 1 {v1}\n\\v 2 {v2}\n\\p\n\\v 3 \\vp 3\\vp*{v3}\n\\v 99 Καὶ ἐγένετο.\n"
    )


class Tools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.athens = w.athens()

    def test_athens_against_its_own_usfm(self):
        with tempfile.TemporaryDirectory() as tmp:
            w.export.export(Path(tmp))
            witness = w.read_witness(sorted(Path(tmp, "usfm").glob("*.usfm")))
        self.assertEqual(witness, self.athens)
        self.assertEqual(w.align(witness, self.athens), [])
        self.assertEqual(w.forms(witness, self.athens), [])

    def test_align_finds_every_planted_error(self):
        witness = w.read_usfm(planted())
        reference = {key: self.athens[key] for key in (("GEN 1:1", 1), ("GEN 1:2", 1),
                                                       ("GEN 1:3", 1), ("GEN 1:4", 1))}
        self.assertEqual(
            w.align(witness, reference),
            [
                ("GEN 1:1", 1, "accents", "ἀρχῇ", "ἀρχὴ"),
                ("GEN 1:1", 1, "accents", "ὁ", "ο"),
                ("GEN 1:2", 1, "accents", "ἀκατασκεύαστος", "ἀκατασκευαστος"),
                ("GEN 1:2", 1, "replace", "ἐπεφέρετο", "ἐπεφόρετο"),
                ("GEN 1:3", 1, "replace", "εἶπεν ὁ", "εἶπευ"),  # adjacent errors merge
                ("GEN 1:3", 1, "insert", "", "δὴ"),
                ("GEN 1:4", 1, "missing", self.athens["GEN 1:4", 1], ""),
                ("GEN 1:99", 1, "extra", "", "Καὶ ἐγένετο."),
            ],
        )

    def test_forms_flags_words_athens_never_prints(self):
        rows = {row[1]: row for row in w.forms(w.read_usfm(planted()), self.athens)}
        self.assertEqual(rows["ἐπεφόρετο"][0], "unknown")
        self.assertEqual(rows["εἶπευ"][0], "unknown")
        self.assertEqual(rows["ἀκατασκευαστος"][0], "accents")
        self.assertIn("ἀκατασκεύαστος", rows["ἀκατασκευαστος"][3].split())
        self.assertNotIn("Κύριος", rows)  # footnotes are not text
        self.assertNotIn("ΓΕΝΕΣΙΣ", rows)  # nor are titles


class Vote(unittest.TestCase):
    def test_vote_names_the_edition_that_stands_alone(self):
        athens = w.athens()
        v1, v2, v3 = (athens[f"GEN 1:{n}", 1] for n in (1, 2, 3))
        self.assertEqual(w.words(v1), "ΕΝ ἀρχῇ ἐποίησεν ὁ Θεὸς τὸν οὐρανὸν καὶ τὴν γῆν".split())
        grabe = (v1.replace("ἀρχῇ", "ἀρχὴ").replace("Θεὸς", "Κύριος")
                 .replace("τὴν", "τῆν"))
        field = (v1.replace("Θεὸς", "Κύριος").replace("οὐρανὸν", "οὐρανὺν")
                 .replace("τὴν", "τὰν").replace("γῆν.", "γῆν δὴ."))
        editions = {
            "grabe": {("GEN 1:1", 1): grabe, ("GEN 1:2", 1): v2,
                      ("GEN 1:3", 1): v3.replace("εἶπεν", "εἶπε")},
            "field": {("GEN 1:1", 1): field, ("GEN 1:2", 1): v2},
        }
        reference = {key: athens[key] for key in (("GEN 1:1", 1), ("GEN 1:2", 1),
                                                  ("GEN 1:3", 1))}
        self.assertEqual(
            w.vote(editions, reference),
            [
                ("GEN 1:1", 1, "lone:grabe", "accents", "ἀρχῇ", "ἀρχὴ", "ἀρχῇ"),
                ("GEN 1:1", 1, "lone:athens", "letters", "Θεὸς", "Κύριος", "Κύριος"),
                ("GEN 1:1", 1, "lone:field", "letters", "οὐρανὸν", "οὐρανὸν", "οὐρανὺν"),
                ("GEN 1:1", 1, "split", "letters", "τὴν", "τῆν", "τὰν"),
                ("GEN 1:1", 1, "lone:field", "letters", "", "", "δὴ"),
                ("GEN 1:3", 1, "split", "letters", "εἶπεν", "εἶπε", "(no verse)"),
            ],
        )

    def test_vote_is_silent_when_editions_agree(self):
        athens = w.athens()
        genesis = {key: text for key, text in athens.items() if key[0].startswith("GEN ")}
        self.assertEqual(w.vote({"a": genesis, "b": genesis}, genesis), [])


if __name__ == "__main__":
    unittest.main()
