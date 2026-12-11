"""Majesty `.q` quest map template header reader and safe entry-name patcher.

A Majesty `.q` template starts with `RGMx\\0\\0\\0\\0RGMx\\0\\0\\0\\0<EntryName>\\0` (or `RGMa...`).
When reusing a stock MX `.q` template, patching `<EntryName>` to match the quest's `<Name>`
(preserving the exact byte length!) ensures the engine executes your GPL entry function rather
than the stock quest's entry function.
"""

from __future__ import annotations

from pathlib import Path

Q_NAME_OFFSET = 16


def read_q_entry_name(path_or_bytes: str | Path | bytes) -> str:
    """Read the NUL-terminated GPL entry function name from a `.q` template header."""
    data = Path(path_or_bytes).read_bytes() if isinstance(path_or_bytes, (str, Path)) else path_or_bytes
    if len(data) < Q_NAME_OFFSET + 2 or not data.startswith(b"RGM"):
        raise ValueError("Not a valid Majesty .q template file")
    end = data.index(b"\0", Q_NAME_OFFSET)
    return data[Q_NAME_OFFSET:end].decode("latin-1")


def patch_q_entry_name(template_bytes: bytes, new_name: str) -> bytes:
    """Return a copy of `template_bytes` with the NUL-terminated header entry name replaced.

    Majesty `.q` headers store `<EntryName>\\0` as a variable-length C-string immediately
    followed by the next header field (`LegeLege...`), so extra NUL padding would shift
    every subsequent byte and corrupt the `.q` parser.
    """
    old_name = read_q_entry_name(template_bytes)
    new_b = new_name.encode("latin-1")
    if len(new_b) > len(old_name):
        raise ValueError(
            f"Quest entry name '{new_name}' ({len(new_b)} chars) exceeds template "
            f"entry slot '{old_name}' ({len(old_name)} chars)."
        )
    end = template_bytes.index(b"\0", Q_NAME_OFFSET)
    return template_bytes[:Q_NAME_OFFSET] + new_b + template_bytes[end:]
