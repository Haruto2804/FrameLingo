"""Run pytest on an isolated copy without operator secrets or live networking."""

import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]


def main():
    with tempfile.TemporaryDirectory(prefix="automationbot-test-") as folder:
        sandbox = Path(folder)
        for pattern in ("*.py", "*.sh", "*.md", "requirements*.txt", ".env.example"):
            for source in ROOT.glob(pattern):
                if source.is_file():
                    shutil.copyfile(source, sandbox / source.name)
        data = sandbox / "data"
        data.mkdir()
        shutil.copyfile(ROOT / "data" / "voices.json", data / "voices.json")
        previews = ROOT / "data" / "voice_previews"
        if previews.is_dir():
            shutil.copytree(previews, data / "voice_previews")
        (sandbox / ".env").write_text("AI_MODEL=gemini-3.5-flash-lite\n", encoding="utf-8")
        (sandbox / "haru_config.json").write_text('{"gemini_model":"gemini-3.5-flash-lite"}', encoding="utf-8")
        (sandbox / ".isolated-test-root").touch()
        keep = {"SYSTEMROOT", "WINDIR", "PATH", "PATHEXT", "COMSPEC", "SYSTEMDRIVE", "PROCESSOR_ARCHITECTURE"}
        env = {key: value for key, value in os.environ.items() if key.upper() in keep}
        env.update({
            "TEMP": folder, "TMP": folder, "TMPDIR": folder, "HOME": folder, "USERPROFILE": folder,
            "LOCALAPPDATA": folder, "APPDATA": folder, "PYTHONUTF8": "1", "PYTHONNOUSERSITE": "1",
            "GEMINI_KEY": "isolated-test-placeholder", "ADMIN_USER_IDS": "12345",
            "TELEGRAM_API_ID": "1", "TELEGRAM_API_HASH": "isolated-test-placeholder",
            "AUTOMATIONBOT_DB_PATH": str(sandbox / "automation_bot.db"),
            "HARUAI_DIR": str(sandbox / "HaruAI-test"), "HARUAI_API_URL": "http://127.0.0.1:4000",
        })
        return subprocess.call([sys.executable, "-m", "pytest", *sys.argv[1:]], cwd=sandbox, env=env)


if __name__ == "__main__":
    raise SystemExit(main())
