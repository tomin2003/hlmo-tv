# SPDX-License-Identifier: GPL-3.0-or-later
"""Launcher preferences. Never expose device identities or arbitrary CSS paths."""
THEMES = ('classic', 'aqua', 'cinema', 'sakura', 'midnight', 'mistral', 'aero')
HINTS = ('auto', 'remote', 'keyboard', 'off')
SOUNDS = ('normal', 'quiet', 'off')


# Only publish the type of the live input, never a device name or address.
hint_source = 'keyboard'


def theme_name(config):
    theme = config.get('theme')
    if theme == "showa":  # Earlier preview builds
        theme = "mistral"
    return theme if theme in THEMES else 'classic'


def launcher_html(template, config):
    # Set the validated theme before any stylesheet or script can render.
    return template.replace('data-theme="classic"', f'data-theme="{theme_name(config)}"', 1)


def preferences(config):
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
    return dict(theme=theme_name(config), hint_source=hint_source,
                hints=hints if hints in HINTS else 'auto', mapped=mapped,
                sounds=sounds if sounds in SOUNDS else 'normal')
