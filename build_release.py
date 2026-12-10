"""Build a source-only release ZIP; include the owner's course data only with --with-data."""
import argparse
from contextlib import closing
import os
from pathlib import Path
import re
import sqlite3
import tempfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parent
SOURCE_FILES = (
    "app.py", "app_logic.py", "gemini_analysis.py", "quiz_generation.py",
    "review_tools.py", "chat_page.py", "study_plan.py", "test_chat_page.py",
    "test_review_tools.py", "test_quiz_attempts.py", "test_ui.py", "test_app_logic.py",
    "test_study_plan.py", "test_build_release.py", "requirements.txt", "run.bat",
    "README.md", "حالة_التطوير.md", "PROJECT_CONTINUITY.md", ".gitignore", "build_release.py",
    ".streamlit/config.toml", ".streamlit/secrets.toml.example",
)
KEY_PATTERN = re.compile(
    rb"(?:sk-[A-Za-z0-9_-]{20,}|AIza[A-Za-z0-9_-]{25,}|ghp_[A-Za-z0-9]{20,}"
    rb"|github_pat_[A-Za-z0-9_]{20,}|hf_[A-Za-z0-9]{20,}|xai-[A-Za-z0-9]{20,}"
    rb"|gsk_[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16})"
)
SECRET_ENV_NAME = re.compile(r"(?:KEY|TOKEN|SECRET|PASSWORD|PASS|CREDENTIAL)", re.IGNORECASE)


def _toml_secrets():
    path = ROOT / ".streamlit" / "secrets.toml"
    if not path.exists():
        return []
    data = tomllib.loads(path.read_text(encoding="utf-8"))

    def values(value):
        if isinstance(value, dict):
            for item in value.values():
                yield from values(item)
        elif isinstance(value, str) and len(value) >= 16:
            yield value.encode()

    return list(values(data))


def _environment_secrets():
    return [value.encode() for name, value in os.environ.items()
            if SECRET_ENV_NAME.search(name) and len(value) >= 16]


def _dotenv_secrets():
    path = ROOT / ".env"
    if not path.exists():
        return []
    values = []
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        value = line.split("=", 1)[1].strip().strip('"').strip("'")
        if len(value) >= 16:
            values.append(value.encode())
    return values


def local_secrets():
    return _toml_secrets() + _environment_secrets() + _dotenv_secrets()


def check_content(name, content, secrets):
    if KEY_PATTERN.search(content) or any(secret in content for secret in secrets):
        raise ValueError(f"Possible credential detected in {name}; archive was not published")


def _data_entries(database, entries, root):
    snapshot_records = []
    with closing(sqlite3.connect(database)) as snapshot:
        if snapshot.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise ValueError("Database integrity check failed")
        if snapshot.execute("PRAGMA foreign_key_check").fetchall():
            raise ValueError("Database foreign key check failed")
        snapshot_records = snapshot.execute("SELECT course_id, stored_name, text_file FROM course_files").fetchall()
    entries["data/study_buddy.db"] = database
    data_root = root / "data" / "course_files"
    for course_id, pdf_name, text_name in snapshot_records:
        for name in (pdf_name, text_name):
            path = data_root / course_id / name
            if not path.resolve().is_relative_to(data_root.resolve()) or path.is_symlink():
                raise ValueError("Unsafe course file path")
            entries[path.relative_to(root).as_posix()] = path


def build(output, with_data=False):
    output = output.resolve()
    if output.is_relative_to(ROOT):
        raise ValueError("Write the ZIP outside the project folder")
    secrets = local_secrets()
    entries = {name: ROOT / name for name in SOURCE_FILES}
    with tempfile.TemporaryDirectory() as temporary:
        temporary = Path(temporary)
        if with_data:
            source_db = ROOT / "data" / "study_buddy.db"
            if not source_db.is_file():
                raise ValueError("--with-data requested but data/study_buddy.db does not exist")
            database = temporary / "study_buddy.db"
            # VACUUM INTO writes one consistent, compact snapshot without touching the live file.
            with closing(sqlite3.connect(source_db)) as source:
                source.execute("VACUUM INTO ?", (str(database),))
            _data_entries(database, entries, ROOT)
        for name, path in entries.items():
            if not path.is_file():
                raise ValueError(f"Missing release file: {name}")
            check_content(name, path.read_bytes(), secrets)
        staged_zip = temporary / "release.zip"
        with zipfile.ZipFile(staged_zip, "w", zipfile.ZIP_DEFLATED) as archive:
            for name, path in sorted(entries.items()):
                archive.write(path, "StudyBuddyAgent/" + name)
        with zipfile.ZipFile(staged_zip) as archive:
            if archive.testzip():
                raise ValueError("ZIP integrity check failed")
            for name in archive.namelist():
                check_content(name, archive.read(name), secrets)
        output.parent.mkdir(parents=True, exist_ok=True)
        staged_output = output.parent / (output.name + ".tmp")
        staged_output.write_bytes(staged_zip.read_bytes())
        staged_output.replace(output)
    mode = "source + owner course data" if with_data else "source only"
    print(f"Created {output.name} ({mode}): {len(entries)} files, "
          f"{output.stat().st_size:,} bytes; secret scan passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT.parent / "StudyBuddyAgent.zip")
    parser.add_argument("--with-data", action="store_true",
                        help="Include the owner's database and course files (private backup)")
    args = parser.parse_args()
    build(args.output, with_data=args.with_data)
