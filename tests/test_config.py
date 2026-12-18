from __future__ import annotations

from pathlib import Path

from rebind.config import RebindConfig, load_config, save_config


def test_config_roundtrip_and_corrupt_recovery(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    assert load_config(cfg_path) == RebindConfig()

    custom = RebindConfig(
        pdf_to_docx_engine="word",
        output_mode="custom",
        custom_output_dir="D:/out",
    )
    save_config(custom, cfg_path)
    loaded = load_config(cfg_path)
    assert loaded == custom

    cfg_path.write_text("{not valid json", encoding="utf-8")
    assert load_config(cfg_path) == RebindConfig()


def test_config_invalid_enum_values_fallback_to_defaults(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.json"
    cfg_path.write_text(
        '{"pdf_to_docx_engine": "unknown", "output_mode": "bogus"}',
        encoding="utf-8",
    )
    assert load_config(cfg_path) == RebindConfig()
