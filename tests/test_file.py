#!/usr/bin/env python
#
# Copyright (C) 2023-2026 James Cherti
# URL: https://github.com/jamescherti/git-smartmv
#
# Distributed under terms of the GNU General Public License version 3.
#
# This program is free software: you can redistribute it and/or modify
# it under the terms of the GNU General Public License as published by
# the Free Software Foundation, either version 3 of the License, or
# (at your option) any later version.
#
# This program is distributed in the hope that it will be useful,
# but WITHOUT ANY WARRANTY; without even the implied warranty of
# MERCHANTABILITY or FITNESS FOR A PARTICULAR PURPOSE.  See the
# GNU General Public License for more details.
#
# You should have received a copy of the GNU General Public License
# along with this program.  If not, see <https://www.gnu.org/licenses/>.
#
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
