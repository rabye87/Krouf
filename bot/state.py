"""Who owns the bot, kept in a file on a persistent Modal Volume.

The rest of the state (the last photo, the busy flag) lives in a modal.Dict, whose entries expire after 7 days without
use. That is fine for a photo, but an expired owner would let the next stranger who finds the bot claim it.
"""
from pathlib import Path

from .handlers import State


class OwnerOnVolume(State):
    def __init__(self, store, volume, path):
        super().__init__(store)
        self.volume, self.path = volume, Path(path)

    def _owner(self):
        if not self.path.exists():
            try:
                self.volume.reload()  # another container may have written it since this one started
            except Exception:
                pass
        if not self.path.exists():
            return None
        text = self.path.read_text().strip()
        return int(text) if text else None

    def get(self, key, default=None):
        if key == "owner":
            owner = self._owner()
            return default if owner is None else owner
        return super().get(key, default)

    def claim(self, key, value):
        if key != "owner":
            return super().claim(key, value)
        current = self._owner()
        if current is not None:
            return current
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text(str(value))
        self.volume.commit()
        return value
