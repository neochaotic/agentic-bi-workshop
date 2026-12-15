"""The warm-up remembers what is done, for one project only."""

import os
import subprocess
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "scripts" / "warmup.sh"


def start(home: Path, project: str) -> None:
    """Run `warmup.sh start` with the background run replaced by nothing."""
    bin_ = home / ".local" / "bin"
    bin_.mkdir(parents=True, exist_ok=True)
    for name in ("nohup", "setsid"):
        (bin_ / name).write_text("#!/bin/sh\nexit 0\n")
        (bin_ / name).chmod(0o755)
    (home / "mirante.env").write_text(f"export PROJECT_ID={project}\n")
    env = {"HOME": str(home), "PATH": os.environ["PATH"]}
    subprocess.run(["bash", str(SCRIPT), "start"], env=env, check=True, capture_output=True)


def test_a_new_project_starts_afresh(tmp_path):
    state = tmp_path / ".mirante-warmup"
    start(tmp_path, "project-one")
    (state / "apis.done").write_text("60\n")
    start(tmp_path, "project-one")
    assert (state / "apis.done").exists()  # same project: what is done stays done
    start(tmp_path, "project-two")
    assert not (state / "apis.done").exists()
