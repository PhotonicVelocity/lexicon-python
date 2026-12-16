"""Regenerate src/lexicon/resources/control_types.py from the vendored API spec.

Run with `make update-control-actions` after refreshing docs/lexicon-api-docs.yaml. PyYAML is
needed only here, so the Makefile target supplies it and it stays out of the package dependencies.
"""

from __future__ import annotations

from pathlib import Path

import yaml

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "docs" / "lexicon-api-docs.yaml"
OUTPUT = ROOT / "src" / "lexicon" / "resources" / "control_types.py"

TEMPLATE = '''"""Types for control actions."""

from __future__ import annotations

from typing import Literal, get_args

# Generated from the Control Actions enum in docs/lexicon-api-docs.yaml by
# scripts/update_control_actions.py, plus the Direct2Cdj_* names Lexicon 1.11 uses for ten of
# the spec's DeckConnect_* actions. Do not edit by hand. The list covers several Lexicon
# versions, so a name here can be one the running Lexicon rejects; see docs/api-issues.md.
ControlAction = Literal[
{names}
]
CONTROL_ACTIONS: tuple[ControlAction, ...] = get_args(ControlAction)
'''


# Lexicon 1.12 renamed DIRECT2CDJ to DeckConnect, and its hotkey actions with it: 1.12 answers
# Direct2Cdj_LoadDeck with "Unknown control action" and accepts DeckConnect_LoadDeck, while
# 1.11 knows only the Direct2Cdj_* names. The spec lists only the DeckConnect_* names, so the
# 1.11 names are added back, each right before its 1.12 name, to keep the type covering both
# versions. Only these ten actions existed in 1.11; later DeckConnect_* actions such as
# DeckConnect_FindDeckTrack have no older name.
LEGACY_NAMES = {
    f"DeckConnect_{suffix}": f"Direct2Cdj_{suffix}"
    for suffix in ["LoadDeck", "LoadEmptyDeck", *(f"LoadDeck{n}" for n in range(1, 9))]
}


def with_legacy_names(names: list[str]) -> list[str]:
    """Insert each legacy action name right before the spec name that replaced it."""
    missing = sorted(set(LEGACY_NAMES) - set(names))
    if missing:
        raise SystemExit(
            f"Spec no longer lists {', '.join(missing)}; update LEGACY_NAMES"
        )
    result: list[str] = []
    for name in names:
        legacy = LEGACY_NAMES.get(name)
        if legacy is not None and legacy not in names:
            result.append(legacy)
        result.append(name)
    return result


class SpecLoader(yaml.SafeLoader):
    """SafeLoader that reads past the JavaScript tags in the spec's generated block."""


# The block of the spec that Lexicon generates (new with 1.12.11) has lines such as
# `description: !<tag:yaml.org,2002:js/undefined> ''`, the tag js-yaml writes for a
# JavaScript `undefined`. PyYAML's safe loader stops on a tag it does not know.
SpecLoader.add_multi_constructor(
    "tag:yaml.org,2002:js/", lambda loader, suffix, node: None
)


def main() -> None:
    spec = yaml.load(SPEC.read_text(), Loader=SpecLoader)
    names = with_legacy_names(spec["components"]["schemas"]["Control Actions"]["enum"])
    OUTPUT.write_text(TEMPLATE.format(names="\n".join(f'    "{n}",' for n in names)))
    print(f"Wrote {len(names)} actions to {OUTPUT.relative_to(ROOT)}")


if __name__ == "__main__":
    main()
