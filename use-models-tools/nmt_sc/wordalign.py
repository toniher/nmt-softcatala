# -*- encoding: utf-8 -*-
#
# Copyright (c) 2026 Softcatalà
#
# This program is free software; you can redistribute it and/or
# modify it under the terms of the GNU Lesser General Public
# License as published by the Free Software Foundation; either
# version 2.1 of the License, or (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the GNU
# Lesser General Public License for more details.

"""Which words of a translation correspond to some words of its source, from the
attention of the translation model. The result is a guess, not an exact alignment."""

import re

# An apostrophe splits: "l'os" is two words.
WORD_REGEX = re.compile(r"[\w·-]+")


def words(text):
    return [match.span() for match in WORD_REGEX.finditer(text)]


def piece_spans(text, pieces):
    """(start, end) in text of every SentencePiece piece, or None if they do not fit the text.

    Pieces never cross a space, so each "▁" starts the next word; within a word the lengths are added up."""
    chunks = [match.span() for match in re.finditer(r"\S+", text)]
    spans, chunk, pos = [], -1, 0
    for piece in pieces:
        if piece.startswith("▁"):
            chunk += 1
            if chunk == len(chunks):
                return None
            pos = chunks[chunk][0]
        if chunk < 0:
            return None
        end = chunks[chunk][1]
        length = len(piece.lstrip("▁"))
        spans.append((min(pos, end), min(pos + length, end)))
        pos += length
    return spans if chunk == len(chunks) - 1 else None


def _word_of_pieces(word_spans, spans):
    """For every piece, the indexes of the words it overlaps."""
    return [[i for i, (start, end) in enumerate(word_spans) if start < piece_end and end > piece_start]
            for piece_start, piece_end in spans]


def aligned_words(attention, source_words, source_pieces, target_words, target_pieces):
    """For every target word, the index of the source word it corresponds to (None if there is none).

    attention: a row per target piece with a weight per source piece. Weights are divided by the
    total each source word gets, so a word that everything looks at does not win everywhere."""
    if not source_words:
        return [None] * len(target_words)

    source_of = _word_of_pieces(source_words, source_pieces)
    weights = [[0.0] * len(source_words) for _ in target_words]
    counts = [0] * len(target_words)
    for row, owners in zip(attention, _word_of_pieces(target_words, target_pieces)):
        for target in owners:
            counts[target] += 1
            for weight, sources in zip(row, source_of):
                for source in sources:
                    weights[target][source] += weight

    weights = [[weight / (count or 1) for weight in row] for row, count in zip(weights, counts)]
    totals = [sum(column) or 1 for column in zip(*weights)]
    result = []
    for row in weights:
        scores = [weight / total for weight, total in zip(row, totals)]
        best = max(range(len(scores)), key=scores.__getitem__)
        result.append(best if scores[best] > 0 else None)
    return result
