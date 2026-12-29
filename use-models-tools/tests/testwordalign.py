# -*- coding: utf-8 -*-
import unittest
from types import SimpleNamespace

from nmt_sc.ctranslate import CTranslate
from nmt_sc.wordalign import aligned_words, piece_spans, words


class AttentionMock():
    """Every target piece looks at the source piece in the same place."""

    def translate_batch(self, source, target_prefix, **kwargs):
        return [SimpleNamespace(attention=[[[float(i == j) for i in range(len(s))] for j in range(len(t))]])
                for s, t in zip(source, target_prefix)]


class TestWordAlign(unittest.TestCase):

    def test_words(self):
        text = "Moll de l'os i cèl·lula."
        self.assertEqual(["Moll", "de", "l", "os", "i", "cèl·lula"], [text[a:b] for a, b in words(text)])

    def test_piece_spans(self):
        text = "El  moll de l'os."
        pieces = ["▁El", "▁mo", "ll", "▁de", "▁l", "'", "os", "."]
        self.assertEqual(["El", "mo", "ll", "de", "l", "'", "os", "."],
                         [text[a:b] for a, b in piece_spans(text, pieces)])

    def test_piece_spans_that_do_not_fit(self):
        self.assertIsNone(piece_spans("a b", ["▁a"]))
        self.assertIsNone(piece_spans("a", ["▁a", "▁b"]))

    def test_word_everything_looks_at_does_not_win(self):
        spans = [(0, 1), (2, 3)]
        self.assertEqual([0, 1], aligned_words([[0.9, 0.1], [0.6, 0.4]], spans, spans, spans, spans))

    def test_align(self):
        ctranslate = CTranslate("tests/data/", "eng-cat", translator=AttentionMock())
        sentence = "Hello everybody. How are you?"
        start = sentence.index("How")
        result = ctranslate.align([(sentence, sentence, [[start, start + 3], [0, 0]]), ("", "Hola", [[0, 1]])])
        self.assertEqual([[(start, start + 3)], []], result[0])
        self.assertEqual([[]], result[1])


if __name__ == '__main__':
    unittest.main()
