"""Safe recorded runs browser and path-traversal-guarded artifact resolver."""

from __future__ import annotations

from datetime import datetime, timezone
import json
from pathlib import Path
from typing import Any

ALLOWED_RUN_FILES = frozenset({"raw.mp4", "overlay.mp4", "topdown.mp4", "log.csv", "meta.json"})
_ORDERED_FILES = ("overlay.mp4", "raw.mp4", "topdown.mp4", "log.csv", "meta.json")


class RunsStore:
    """Lists completed run folders under runs/ and resolves whitelisted artifacts safely."""

    def __init__(self, runs_dir: Path | str = Path("runs")) -> None:
        self._runs_dir = Path(runs_dir)

    @property
    def runs_dir(self) -> Path:
        return self._runs_dir

    def list_runs(self) -> list[dict[str, Any]]:
        """List recorded run folders sorted newest-first with summary metrics."""
        if not self._runs_dir.is_dir():
            return []

        items: list[tuple[float, dict[str, Any]]] = []
        for entry in self._runs_dir.iterdir():
            if not entry.is_dir() or entry.name == "training" or entry.name.startswith((".", "_")):
                continue
            files = [name for name in _ORDERED_FILES if (entry / name).is_file()]
            if not files:
                continue

            meta: dict[str, Any] = {}
            meta_path = entry / "meta.json"
            if meta_path.is_file():
                try:
                    loaded = json.loads(meta_path.read_text(encoding="utf-8"))
                    if isinstance(loaded, dict):
                        meta = loaded
                except Exception:
                    meta = {}

            mtime = entry.stat().st_mtime
            created_at = str(
                meta.get("created_at")
                or datetime.fromtimestamp(mtime, tz=timezone.utc).isoformat(timespec="seconds")
            )
            race_tel = meta.get("race_telemetry") if isinstance(meta.get("race_telemetry"), dict) else {}
            summary = {
                "run_id": entry.name,
                "source": str(meta.get("source") or "unknown"),
                "created_at": created_at,
                "frames": int(meta.get("frames") or 0),
                "duration_s": float(meta.get("duration_s") or 0.0),
                "mean_fps": float(meta.get("mean_fps") or 0.0),
                "laps_completed": (
                    int(race_tel["laps_completed"]) if "laps_completed" in race_tel else None
                ),
                "lane_exits": (
                    int(race_tel["lane_exits"]) if "lane_exits" in race_tel else None
                ),
                "files": files,
            }
            items.append((mtime, summary))

        items.sort(key=lambda pair: (pair[0], pair[1]["run_id"]), reverse=True)
        return [pair[1] for pair in items]

    def resolve_artifact(self, run_id: str, filename: str) -> Path:
        """Validate run_id & filename against traversal and whitelist; return resolved Path."""
        if (
            not isinstance(run_id, str)
            or not run_id
            or "/" in run_id
            or "\\" in run_id
            or ".." in run_id
            or run_id.startswith((".", "_"))
        ):
            raise ValueError(f"Invalid run_id: {run_id!r}")
        if filename not in ALLOWED_RUN_FILES:
            raise ValueError(f"Disallowed artifact filename: {filename!r}")

        root = self._runs_dir.resolve()
        candidate = (root / run_id / filename).resolve()
        if not candidate.is_relative_to(root) or candidate.parent.name != run_id:
            raise ValueError("Path traversal rejected")
        if not candidate.is_file():
            raise FileNotFoundError(f"Run artifact not found: {run_id}/{filename}")
        return candidate
