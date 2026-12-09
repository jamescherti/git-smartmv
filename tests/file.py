#!/usr/bin/env python
"""Tests for the File class."""

import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from git_smartmv.file import File


def test_file() -> None:
    """Test the File class."""
    with TemporaryDirectory("test_smartmv") as tmpdir:
        git_dir = Path(tmpdir).joinpath("repo")
        git_dir.mkdir()
        try:
            file_path = git_dir.joinpath("file")
            with file_path.open("w", encoding="utf-8") as fhandler:
                fhandler.write("Hello world")
            subprocess.check_call(["git", "init"], cwd=git_dir)

            file_class = File(file_path)
            assert file_class.path.resolve() == file_path.resolve()
            assert file_class.git_toplevel().resolve() == git_dir.resolve()

            assert not file_class.is_tracked_by_git()
            subprocess.check_call(["git", "add", "file"], cwd=git_dir)
            assert file_class.is_tracked_by_git()
        finally:
            shutil.rmtree(git_dir)
