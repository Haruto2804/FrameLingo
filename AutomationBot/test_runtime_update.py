"""Run deployment helpers in a temporary directory with fake process/Git commands."""
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest


ROOT = Path(__file__).resolve().parent
BASH = ("C:/Program Files/Git/bin/bash.exe" if os.name == "nt" else shutil.which("bash"))


@unittest.skipUnless(BASH and Path(BASH).is_file(), "Bash is unavailable")
class RuntimeUpdateTests(unittest.TestCase):
    def run_script(self, script, directory):
        env = {**os.environ, "AUTOMATIONBOT_MAINTENANCE_PYTHON": sys.executable}
        env["AUTOMATIONBOT_DB_PATH"] = str(Path(directory) / "fixture.db")
        return subprocess.run([BASH, "-c", script], cwd=directory, env=env,
                              capture_output=True, text=True, encoding="utf-8", errors="replace")

    def test_shell_syntax(self):
        for name in ("runtime_state.sh", "start.sh", "update.sh", "cleanup_vps.sh"):
            subprocess.run([BASH, "-n", str(ROOT / name)], check=True, capture_output=True)

    def test_update_restores_runtime_files_and_keeps_recovery_copy(self):
        with tempfile.TemporaryDirectory() as directory:
            script = f'''
set -e
source '{(ROOT / 'runtime_state.sh').as_posix()}'
pm2() {{
    if [ "$1" = pid ]; then echo 123; else echo "pm2 $*" >> calls.log; fi
}}
docker() {{ return 1; }}
pgrep() {{ return 1; }}
git() {{
    if [ "$1" = pull ]; then
        printf 'upstream queue' > video_queue.json
        printf 'upstream batch' > batch_state.json
    fi
    return 0
}}
printf 'local queue' > video_queue.json
printf 'local batch' > batch_state.json
printf 'recovery queue' > video_queue.json.bak
AUTOMATIONBOT_BACKUP_DIR="$PWD/backups"
prepare_runtime_update
pull_code_preserving_runtime
[ "$(cat video_queue.json)" = 'local queue' ]
[ "$(cat batch_state.json)" = 'local batch' ]
[ "$(cat video_queue.json.bak)" = 'recovery queue' ]
[ "$(cat "$RUNTIME_SNAPSHOT/video_queue.json")" = 'local queue' ]
grep -q 'pm2 stop automationbot' calls.log
RUNTIME_UPDATE_DONE=1
'''
            result = self.run_script(script, directory)
            self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_failed_pull_restores_snapshot_and_restarts_original_manager(self):
        with tempfile.TemporaryDirectory() as directory:
            script = f'''
set -e
source '{(ROOT / 'runtime_state.sh').as_posix()}'
pm2() {{
    if [ "$1" = pid ]; then echo 123; else echo "pm2 $*" >> calls.log; fi
}}
docker() {{ return 1; }}
pgrep() {{ return 1; }}
git() {{
    if [ "$1" = pull ]; then printf 'partial update' > video_queue.json; return 17; fi
    return 0
}}
printf 'original queue' > video_queue.json
AUTOMATIONBOT_BACKUP_DIR="$PWD/backups"
prepare_runtime_update
pull_code_preserving_runtime
'''
            result = self.run_script(script, directory)
            self.assertEqual(result.returncode, 17, result.stdout + result.stderr)
            self.assertEqual((Path(directory) / "video_queue.json").read_text(), "original queue")
            self.assertIn("pm2 restart automationbot", (Path(directory) / "calls.log").read_text())

    def test_failed_start_preserves_any_newly_committed_queue_entries(self):
        with tempfile.TemporaryDirectory() as directory:
            script = f'''
set -e
source '{(ROOT / 'runtime_state.sh').as_posix()}'
pm2() {{
    if [ "$1" = pid ]; then echo 123; else echo "pm2 $*" >> calls.log; fi
}}
docker() {{ return 1; }}
pgrep() {{ return 1; }}
git() {{ return 0; }}
printf 'original queue' > video_queue.json
AUTOMATIONBOT_BACKUP_DIR="$PWD/backups"
prepare_runtime_update
pull_code_preserving_runtime
begin_runtime_start pm2
printf 'new work after startup' > video_queue.json
false
'''
            result = self.run_script(script, directory)
            self.assertEqual(result.returncode, 1, result.stdout + result.stderr)
            self.assertEqual((Path(directory) / "video_queue.json").read_text(), "new work after startup")
            self.assertNotIn("pm2 restart automationbot", (Path(directory) / "calls.log").read_text())


if __name__ == "__main__":
    unittest.main()
