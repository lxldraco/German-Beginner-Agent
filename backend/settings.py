"""Demo-wide test controls, separate from real learner preferences."""
from dataclasses import dataclass, asdict
from pathlib import Path
import math
import os

from .storage import read_json

DEFAULT_SETTINGS_PATH = Path(__file__).with_name("Test_Setting.json")


@dataclass(frozen=True)
class TestSettings:
    questions_per_module: int = 20
    accuracy_interval: int = 10
    old_new_ratio: dict | None = None

    @classmethod
    def load(cls, path=None):
        path = Path(path or os.getenv("GBA_TEST_SETTINGS") or DEFAULT_SETTINGS_PATH)
        raw = read_json(path, None)
        if raw is None:
            raise FileNotFoundError(f"Cannot find test settings: {path}")
        if not isinstance(raw, dict):
            raise ValueError("Test_Setting.json must contain a JSON object")
        n = raw.get("questions_per_module", 20)
        interval = raw.get("accuracy_interval", 10)
        ratio = raw.get("old_new_ratio")
        # The demo initially guarantees 50 unique questions per module.
        if type(n) is not int or not 1 <= n <= 50:
            raise ValueError("questions_per_module must be an integer from 1 to 50")
        if type(interval) is not int or not 1 <= interval <= 50:
            raise ValueError("accuracy_interval must be an integer from 1 to 50")
        if ratio is not None:
            if (not isinstance(ratio, dict) or set(ratio) != {"old", "new"} or
                    any(type(x) not in (int, float) or not math.isfinite(x) or x < 0 for x in ratio.values()) or
                    not math.isfinite(sum(ratio.values())) or sum(ratio.values()) <= 0):
                raise ValueError("old_new_ratio must be null or {old: nonnegative number, new: nonnegative number}")
            ratio = dict(ratio)
        return cls(n, interval, ratio)

    def old_target(self):
        if self.old_new_ratio is None:
            return None
        old, new = self.old_new_ratio["old"], self.old_new_ratio["new"]
        return math.floor(self.questions_per_module * (old / (old + new)) + 0.5)

    def snapshot(self):
        return asdict(self)
