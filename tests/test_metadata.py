"""
Test pliku metadata.txt – tak, jak czyta go plugins.qgis.org (configparser z interpolacją).

Pojedynczy znak '%' (np. „95 %” w changelogu) odrzuca paczkę przy wgrywaniu:
„'%' must be followed by '%' or '('”.

Uruchomienie:  python tests/test_metadata.py   (wystarczy zwykły Python)
"""
import configparser
import os
import re
import sys

PLUGIN_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
METADATA = os.path.join(PLUGIN_DIR, "metadata.txt")

REQUIRED = ["name", "qgisMinimumVersion", "description", "about", "version",
            "author", "email", "repository"]


def read():
    cp = configparser.ConfigParser()
    with open(METADATA, encoding="utf-8") as f:
        cp.read_file(f)
    return cp


def test_every_value_interpolates():
    """Każda wartość musi przejść get() z domyślną interpolacją (jak walidator repozytorium)."""
    cp = read()
    for key in cp["general"]:
        cp.get("general", key)


def test_no_percent_sign():
    """Bez '%' w ogóle – '%%' też wygląda źle, jeśli ktoś czyta plik bez interpolacji."""
    with open(METADATA, encoding="utf-8") as f:
        for no, line in enumerate(f, 1):
            assert "%" not in line, f"metadata.txt:{no}: znak '%'"


def test_required_fields():
    cp = read()
    for key in REQUIRED:
        assert cp.get("general", key).strip(), f"brak pola {key}"


def test_changelog_starts_with_version():
    cp = read()
    version = cp.get("general", "version").strip()
    assert re.fullmatch(r"\d+\.\d+\.\d+", version), version
    first = cp.get("general", "changelog").strip().splitlines()[0]
    assert first.split()[0] == version, f"changelog zaczyna się od „{first}”, wersja {version}"


if __name__ == "__main__":
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    tests = [v for k, v in sorted(globals().items()) if k.startswith("test_")]
    failed = 0
    for t in tests:
        try:
            t()
            print(f"OK    {t.__name__}")
        except Exception as e:  # noqa: BLE001
            failed += 1
            print(f"FAIL  {t.__name__}: {type(e).__name__}: {str(e)[:160]}")
    print(f"{len(tests) - failed}/{len(tests)} OK")
    sys.exit(1 if failed else 0)
