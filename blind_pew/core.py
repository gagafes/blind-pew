# SPDX-License-Identifier: MIT
# Copyright (c) 2026 Andrey Popovich
"""Streaming offline transliteration for contextual and sequence-based profiles."""
from functools import lru_cache
import json
from pathlib import Path


@lru_cache(maxsize=1)
def profiles():
    path = Path(__file__).resolve().parent.parent / 'data' / 'profiles.json'
    return {p['id']: p for p in json.loads(path.read_text(encoding='utf-8'))['profiles']}


def engines():
    for profile in profiles().values():
        for base in ('us', 'de'):
            yield f"blind-pew:{profile['id']}:{base}", profile, base


class Composer:
    """Hold only the suffix a subsequent keystroke can still change.

    Sequence profiles retain the unfinished input token for longest matching.
    The pending string is rendered text, so Backspace removes a visible letter,
    including a letter produced from multiple input keys. Finalized text is
    never read back from the client or edited through synthetic Backspaces.
    """
    def __init__(self, profile_id='ru'):
        self.profile = profiles()[profile_id]
        self.pending = ''
        self.sequences = self.profile.get('sequences', {})
        self.raw = ''
        self.prefixes = {key[:i] for key in self.sequences for i in range(1, len(key))}
        for rules in self.profile.get('rules', {}).values():
            for context, _ in rules:
                self.prefixes.update(context[:i] for i in range(1, len(context) + 1))
        self.max_pending = max(map(len, self.prefixes), default=0)

    def feed(self, char):
        if len(char) != 1:
            raise ValueError('feed requires one Unicode character')
        if self.sequences:
            self.raw += char
            committed = ''
            while self.raw and self.raw not in self.prefixes:
                token, rendered = self._first_token(self.raw)
                committed += rendered
                self.raw = self.raw[len(token):]
            self.pending = self._render_raw()
            return committed
        rendered = self.pending + char
        for context, replacement in self.profile['rules'].get(char, ()):
            if self.pending.endswith(context):
                rendered = self.pending[:len(self.pending) - len(context)] + replacement
                break
        keep = 0
        for size in range(1, min(len(rendered), self.max_pending) + 1):
            if rendered[-size:] in self.prefixes:
                keep = size
        cut = len(rendered) - keep
        committed, self.pending = rendered[:cut], rendered[cut:]
        return committed

    def _first_token(self, raw):
        for size in range(len(raw), 0, -1):
            token = raw[:size]
            if token in self.sequences:
                return token, self.sequences[token]
        return raw[0], raw[0]

    def _render_raw(self):
        raw = self.raw
        text = ''
        while raw:
            token, rendered = self._first_token(raw)
            text += rendered
            raw = raw[len(token):]
        return text

    def backspace(self):
        if self.raw:
            # Remove one visible character, including a sign composed from
            # several keys. Also consume a pending silent SERA delimiter.
            self.raw = self.pending[:-1]
            self.pending = self.raw
            return True
        if not self.pending:
            return False
        self.pending = self.pending[:-1]
        return True

    def flush(self):
        self.raw = ''
        text, self.pending = self.pending, ''
        return text

    def clear(self):
        self.raw = ''
        self.pending = ''


def convert(text, profile_id='ru', reverse=False):
    return ''.join(convert_chunks((text,), profile_id, reverse))


def convert_chunks(chunks, profile_id='ru', reverse=False):
    """Convert bounded chunks without losing combinations at their boundaries."""
    profile = profiles()[profile_id]
    if reverse:
        for chunk in chunks:
            yield ''.join(profile['reverse'].get(ch, ch) for ch in chunk)
    else:
        composer = Composer(profile_id)
        for chunk in chunks:
            yield ''.join(composer.feed(ch) for ch in chunk)
        yield composer.flush()
