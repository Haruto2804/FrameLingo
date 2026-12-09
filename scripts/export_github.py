"""Export the runnable source tree without copying local state or Git history."""

import argparse
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZipFile


ROOT = Path(__file__).resolve().parents[1]

SOURCE_PATTERNS = (
    ".env.example",
    ".gitattributes",
    ".gitignore",
    ".github/workflows/docker.yml",
    "README.md",
    "compose.yaml",
    "scripts/docker-smoke.sh",
    "scripts/export_github.py",
    "AutomationBot/.dockerignore",
    "AutomationBot/.env.example",
    "AutomationBot/.gitignore",
    "AutomationBot/Dockerfile",
    "AutomationBot/requirements*.txt",
    "AutomationBot/*.py",
    "AutomationBot/fonts/*.ttf",
    "AutomationBot/fonts/licenses/*.txt",
    "AutomationBot/skills/*/SKILL.md",
    "AutomationBot/data/voices.json",
    "AutomationBot/RUNBOOK.md",
    "AutomationBot/cleanup_vps.sh",
    "AutomationBot/docker-compose.yml",
    "AutomationBot/runtime_state.sh",
    "AutomationBot/start.sh",
    "AutomationBot/tools/test_isolated.py",
    "AutomationBot/update.sh",
    "HaruAI/.dockerignore",
    "HaruAI/.env.example",
    "HaruAI/.gitignore",
    "HaruAI/Dockerfile",
    "HaruAI/README.md",
    "HaruAI/requirements.txt",
    "HaruAI/backend/package*.json",
    "HaruAI/backend/tsconfig.json",
    "HaruAI/backend/src/**/*.ts",
    "HaruAI/worker/**/*.py",
    "HaruAI/worker/fonts/*.ttf",
    "HaruAI/worker/fonts/licenses/*.txt",
)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Output ZIP, for example FrameLingo-GitHub.zip")
    args = parser.parse_args()

    sources = set()
    for pattern in SOURCE_PATTERNS:
        matches = [
            path for path in ROOT.glob(pattern)
            if path.is_file() and path.resolve() == path
        ]
        if not matches:
            parser.error(f"Missing release files for {pattern}")
        sources.update(matches)

    with ZipFile(args.output, "w", compression=ZIP_DEFLATED) as archive:
        for path in sorted(sources):
            destination = Path("FrameLingo") / path.relative_to(ROOT)
            if path.suffix == ".sh":
                script = path.read_text(encoding="utf-8-sig")
                archive.writestr(destination.as_posix(), script)
            else:
                archive.write(path, destination)
    print(f"{args.output.resolve()} ({len(sources)} files)")


if __name__ == "__main__":
    main()
