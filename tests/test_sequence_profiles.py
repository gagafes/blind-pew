# SPDX-License-Identifier: MIT
import re
import unittest
from pathlib import Path

from blind_pew.core import Composer, convert, convert_chunks, profiles


class SequenceProfiles(unittest.TestCase):
    def test_amharic_source_matches_at_every_chunk_boundary(self):
        source = Path(__file__).resolve().parents[1] / 'data/am-sera.mim'
        entries = {}
        for line in source.read_text(encoding='utf-8').splitlines():
            if line.lstrip().startswith('("'):
                match = re.fullmatch(r'\s*\("([^"]+)" (?:\?\\?(.)|"([^"]*)")\)\s*(?:;.*)?', line)
                self.assertIsNotNone(match, line)
                key, single, text = match.groups()
                entries[key] = single if single is not None else text
        self.assertEqual(len(entries), 657)
        self.assertEqual(entries, profiles()['am-sera']['sequences'])
        for key, expected in entries.items():
            for split in range(len(key) + 1):
                self.assertEqual(''.join(convert_chunks([key[:split], key[split:]], 'am-sera')),
                                 expected, (key, split))

    def test_greek_words_case_and_marks(self):
        for keys, expected in [("ko'smos*", 'κόσμος'), ("Ellhnika'", 'Ελληνικά'),
                               ("i\"'", 'ΐ'), ("y\"'", 'ΰ'), ("W'", 'Ώ'),
                               ('Th CH Ps', 'Θ Χ Ψ'), ('s s*', 'σ ς')]:
            self.assertEqual(convert(keys, 'el'), expected)
            self.assertEqual(convert(convert(expected, 'el', reverse=True), 'el'), expected)

    def test_visible_backspace_and_clearing_preedit(self):
        for profile, keys, visible in [('am-sera', 'he', 'ሀ'), ('el', 'i"', 'ϊ')]:
            composer = Composer(profile)
            for letter in keys:
                self.assertEqual(composer.feed(letter), '')
            self.assertEqual(composer.pending, visible)
            self.assertTrue(composer.backspace())
            self.assertEqual(composer.flush(), '')
            composer.feed(keys[0])
            composer.clear()
            self.assertEqual(composer.flush(), '')
        composer = Composer('am-sera')
        composer.feed("'")
        self.assertTrue(composer.backspace())
        self.assertFalse(composer.backspace())
