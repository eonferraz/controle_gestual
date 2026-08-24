import tempfile
from pathlib import Path

from config_manager import DEFAULT_CONFIG
from profiles import ProfileStore


def test_builtin_profile_applies_without_removing_other_sections():
    with tempfile.TemporaryDirectory() as d:
        store = ProfileStore(Path(d) / "profiles.json")
        result = store.apply("Precisão", DEFAULT_CONFIG)
        assert result["cursor"]["max_speed_px_per_second"] == 3000
        assert "gestures_compound" in result
        assert result["profiles"]["active"] == "Precisão"


def test_custom_profile_roundtrip():
    with tempfile.TemporaryDirectory() as d:
        path = Path(d) / "profiles.json"
        store = ProfileStore(path)
        name = store.save_custom("Minha câmera", DEFAULT_CONFIG)
        assert name == "Minha câmera"
        store2 = ProfileStore(path)
        assert "Minha câmera" in store2.names()
        result = store2.apply("Minha câmera", DEFAULT_CONFIG)
        assert result["cursor"]["movement_range_percent"] == DEFAULT_CONFIG["cursor"]["movement_range_percent"]
