"""JSON file-backed persistence adapters implementing SettingsRepositoryPort & CalibrationRepositoryPort."""

from __future__ import annotations

import json
from pathlib import Path

from backend.domain.models import BoardSettings, CalibrationData


class JsonSettingsRepository:
    """Persists BoardSettings to a local JSON file."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> BoardSettings:
        if self._path.exists():
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                return BoardSettings.model_validate(data)
            except Exception:
                pass
        return BoardSettings()

    def save(self, settings: BoardSettings) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(settings.model_dump_json(indent=2), encoding="utf-8")


class JsonCalibrationRepository:
    """Persists CalibrationData to a local JSON file."""

    def __init__(self, path: Path) -> None:
        self._path = path

    def load(self) -> CalibrationData:
        if self._path.exists():
            try:
                data = json.loads(self._path.read_text(encoding="utf-8"))
                return CalibrationData.model_validate(data)
            except Exception:
                pass
        return CalibrationData()

    def save(self, calibration: CalibrationData) -> None:
        self._path.parent.mkdir(parents=True, exist_ok=True)
        self._path.write_text(calibration.model_dump_json(indent=2), encoding="utf-8")
