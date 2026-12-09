"""Build source and course data, excluding credentials and caches."""
import argparse
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import tempfile
import tomllib
import zipfile

ROOT = Path(__file__).resolve().parent
SOURCE_FILES = (
    "app.py", "app_logic.py", "gemini_analysis.py", "quiz_generation.py",
    "review_tools.py", "chat_page.py", "test_chat_page.py", "test_review_tools.py",
    "test_quiz_attempts.py", "test_ui.py", "requirements.txt", "run.bat",
    "README.md", "حالة_التطوير.md", "PROJECT_CONTINUITY.md", ".gitignore", "build_release.py",
    ".streamlit/secrets.toml.example",
)
KEY_PATTERN = re.compile(rb"(?:sk-[A-Za-z0-9_-]{24,}|AIza[A-Za-z0-9_-]{25,})")


def local_secrets():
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


def check_content(name, content, secrets):
    if KEY_PATTERN.search(content) or any(secret in content for secret in secrets):
        raise ValueError(f"Possible credential detected in {name}; archive was not published")


def build(output):
    output = output.resolve()
    if output.is_relative_to(ROOT):
        raise ValueError("Write the ZIP outside the project folder")
    secrets = local_secrets()
    with tempfile.TemporaryDirectory() as temporary:
        temporary = Path(temporary)
        database = temporary / "study_buddy.db"
        source_db = ROOT / "data" / "study_buddy.db"
        with closing(sqlite3.connect(source_db.as_uri() + "?mode=ro", uri=True)) as source:
            with closing(sqlite3.connect(database)) as snapshot:
                source.backup(snapshot)
                if snapshot.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
                    raise ValueError("Database integrity check failed")
                if snapshot.execute("PRAGMA foreign_key_check").fetchall():
                    raise ValueError("Database foreign key check failed")
                records = snapshot.execute("SELECT course_id, stored_name, text_file FROM course_files").fetchall()
        entries = {name: ROOT / name for name in SOURCE_FILES}
        entries["data/study_buddy.db"] = database
        data_root = ROOT / "data" / "course_files"
        for course_id, pdf_name, text_name in records:
            for name in (pdf_name, text_name):
                path = data_root / course_id / name
                if not path.resolve().is_relative_to(data_root.resolve()) or path.is_symlink():
                    raise ValueError("Unsafe course file path")
                entries[path.relative_to(ROOT).as_posix()] = path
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
        staged_output = output.with_suffix(".zip.tmp")
        staged_output.write_bytes(staged_zip.read_bytes())
        staged_output.replace(output)
    print(f"Created {output.name}: {len(entries)} files, {output.stat().st_size:,} bytes; secret scan passed")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT.parent / "StudyBuddyAgent.zip")
    build(parser.parse_args().output)
