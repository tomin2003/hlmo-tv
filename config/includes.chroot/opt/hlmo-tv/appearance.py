# SPDX-License-Identifier: GPL-3.0-or-later
"""Launcher preferences. Never expose device identities or arbitrary CSS paths."""
THEMES = ('classic', 'aqua', 'cinema', 'sakura', 'midnight', 'mistral', 'aero')
HINTS = ('auto', 'remote', 'keyboard', 'off')
SOUNDS = ('normal', 'quiet', 'off')


def preferences(config):
    theme = config.get('theme')
    if theme == "showa":  # Earlier preview builds
        theme = "mistral"
    hints = config.get('hints')
    sounds = config.get('sounds')
    mapping = config.get('remote', {})
    keys = mapping.get('keys', {})
    mapped = {}
    if mapping.get('device') and isinstance(keys, dict) and keys:
        from remote import KEYS, ecodes
        for raw, target in keys.items():
            action = next((name for name, code in KEYS.items() if code == target), None)
            if action and isinstance(raw, str) and raw.isdecimal() and len(raw) <= 5:
                name = ecodes.KEY.get(int(raw))
                mapped[action] = name if isinstance(name, str) else ''
    return dict(theme=theme if theme in THEMES else 'classic',
                hints=hints if hints in HINTS else 'auto', mapped=mapped,
                sounds=sounds if sounds in SOUNDS else 'normal')
