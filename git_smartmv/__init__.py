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
"""A command-line tool that can decide whether to use `git mv` or `mv`."""

import argparse
import logging
import os
import shutil
import subprocess
import sys
from pathlib import Path


class CliError(Exception):
    """Error with the command-line interface."""


class GitError(Exception):
    """Error with Git."""


class Smartmv:
    """The command-line interface."""

    exe_name = Path(sys.argv[0]).name

    def __init__(self) -> None:
        """Initialize the Smartmv instance."""
        logging.basicConfig(
            level=logging.INFO, stream=sys.stdout, format="[%(name)s] %(message)s"
        )
        self._logger = logging.getLogger(self.exe_name)

        for cmd in ("mv", "git"):
            if not shutil.which(cmd):
                err_str = f"{self.exe_name}: '{cmd}': command not found"
                raise CliError(err_str)

        self._reset()

    def _reset(self) -> None:
        """Reset all instance state to defaults."""
        self._args: argparse.Namespace | None = None
        self._cwd_git_toplevel: Path | None = None
        self._source_paths: list[Path] = []
        self._dest_path: Path = Path()
        self._classified_source_paths: dict[str, list[Path]] = {
            "mv": [],
            "git mv": [],
        }
        self._dest_git_repo: Path | None = None
        self._mv_commands: dict[str, list[str]] = {}

    def main(self) -> None:
        """Run the main workflow."""
        self._reset()

        try:
            self._cwd_git_toplevel = self.get_git_toplevel(".")
        except GitError:
            self._cwd_git_toplevel = None

        self._parse_args()

        self._step1_parse_paths()
        self._step2_classify_paths()
        self._step3_gen_mv_commands()
        self._step4_warn_if_file_count_exceeds_threshold()
        self._step5_execute_mv_commands()

    def _parse_args(self) -> None:
        desc = str(__doc__).splitlines()[0]
        usage = "%(prog)s [--option] <SOURCE>... <DEST>"
        parser = argparse.ArgumentParser(description=desc, usage=usage)
        parser.add_argument(
            "files",
            metavar="args",
            type=str,
            nargs="+",
            help="Files and/or directories",
        )

        list_opts = [
            (
                "-v",
                "--verbose",
                (
                    "Report the names of the files and/or directories as they "
                    "are being moved."
                ),
            ),
            (
                "-f",
                "--force",
                (
                    "Force renaming or moving of files and/or directories even if "
                    "the destination exists."
                ),
            ),
            (
                "-p",
                "--non-interactive",
                (
                    "Do not prompt the user to confirm before executing 'mv' "
                    "and/or 'git mv' commands."
                ),
            ),
        ]

        parser.add_argument(
            "-w",
            "--warning-threshold",
            type=int,
            required=False,
            default=-1,
            help=(
                "This will raise a warning if the number of files "
                "or directories being moved exceeds the specified amount"
            ),
        )

        for opt, long_opt, help_str in list_opts:
            parser.add_argument(
                opt, long_opt, action="store_true", default=False, help=help_str
            )

        self._args = parser.parse_args()
        if len(self._args.files) < 2:
            print(
                f"{self.exe_name}: missing destination file operand after "
                f"'{self._args.files[0]}'",
                file=sys.stderr,
            )
            sys.exit(1)

    def _require_args(self) -> argparse.Namespace:
        """Return the parsed command-line arguments.

        Raises:
            RuntimeError: if the arguments have not been parsed yet.
        """
        if self._args is None:
            raise RuntimeError("the command-line arguments were not parsed")
        return self._args

    def _step1_parse_paths(self) -> None:
        """Parse the source and destination paths from the arguments."""
        args = self._require_args()
        self._source_paths = [Path(item) for item in args.files[0:-1]]
        self._dest_path = Path(args.files[-1])
        self._logger.debug("source_paths: %s", str(self._source_paths))
        self._logger.debug("dest_path: %s", str(self._dest_path))

        if len(self._source_paths) > 1 and not self._dest_path.is_dir():
            print(
                f"{self.exe_name}: target '{self._dest_path}' is not a directory",
                file=sys.stderr,
            )
            sys.exit(1)

        try:
            if self._dest_path.exists():
                # The file/directory will be MOVED. Retrieve the the Git
                # top-level directory of the destination directory, and store
                # it in a variable.
                self._dest_git_repo = self.get_git_toplevel(self._dest_path)
            else:
                # The file/directory will be RENAMED. Retrieve the the Git
                # top-level directory of the parent directory, and store
                # it in a variable.
                self._dest_git_repo = self.get_git_toplevel(
                    self._dest_path.absolute().parent
                )
        except GitError:
            self._dest_git_repo = None

        self._logger.debug("dest_git_repo: %s", str(self._dest_git_repo))

        for origin_path in self._source_paths:
            if not (origin_path.is_symlink() or origin_path.exists()):
                print(
                    f"{self.exe_name}: cannot stat '{origin_path}': "
                    "No such file or directory",
                    file=sys.stderr,
                )
                sys.exit(1)

    def _step2_classify_paths(self) -> None:
        for origin_path in self._source_paths:
            origin_git_repo = None
            origin_path_tracked = None
            try:
                origin_git_repo = self.get_git_toplevel(origin_path)
            except GitError:
                pass
            else:
                self._logger.debug("")
                self._logger.debug(
                    "origin_git_repo: %s -> %s", str(origin_path), str(origin_git_repo)
                )

                origin_path_tracked = self.is_tracked_by_git(origin_path)
                self._logger.debug(
                    "origin_is_tracked: %s -> %s",
                    str(origin_path),
                    str(origin_path_tracked),
                )

            if origin_path_tracked and origin_git_repo == self._dest_git_repo:
                if self._cwd_git_toplevel and self._cwd_git_toplevel == origin_git_repo:
                    self._classified_source_paths["git mv"].append(origin_path)
                else:
                    self._classified_source_paths["git mv"].append(
                        origin_path.absolute()
                    )
            else:
                self._classified_source_paths["mv"].append(origin_path)

    def _step3_gen_mv_commands(self) -> None:
        """Generate the mv commands for the classified source paths."""
        args = self._require_args()
        specify_repo = True
        if self._cwd_git_toplevel and self._cwd_git_toplevel == self._dest_git_repo:
            specify_repo = False

        commands = {
            "git mv": ["git"]
            + (["-C", str(self._dest_git_repo)] if specify_repo else [])
            + ["mv", "-f"]
            if self._dest_git_repo
            else ["git", "mv"],
            "mv": ["mv"],
        }

        for cmd_type in ("git mv", "mv"):
            if not self._classified_source_paths[cmd_type]:
                continue

            try:
                self._mv_commands[cmd_type]
            except KeyError:
                self._mv_commands[cmd_type] = []

            self._mv_commands[cmd_type] += commands[cmd_type]

            if args.verbose:
                self._mv_commands[cmd_type] += ["--verbose"]

            if cmd_type == "mv" and args.force:
                self._mv_commands[cmd_type] += ["-f"]

            self._mv_commands[cmd_type] += [
                str(item) for item in self._classified_source_paths[cmd_type]
            ]

            if cmd_type == "git mv":
                if (
                    self._cwd_git_toplevel
                    and self._cwd_git_toplevel == self._dest_git_repo
                ):
                    self._mv_commands[cmd_type].append(str(self._dest_path))
                else:
                    self._mv_commands[cmd_type].append(str(self._dest_path.absolute()))
            elif cmd_type == "mv":
                self._mv_commands[cmd_type].append(str(self._dest_path))

    def _step4_warn_if_file_count_exceeds_threshold(self) -> None:
        """Display a warning before moving a large number of files/folders."""
        args = self._require_args()
        if args.warning_threshold < 0:
            return

        # Display
        num_files = 0
        not_displayed_files = set()
        for source_path in self._source_paths:
            if source_path.is_dir():
                for sub_path in source_path.glob("**/*"):
                    if not sub_path.is_dir():
                        not_displayed_files.add(str(sub_path))
                        num_files += 1
            else:
                not_displayed_files.add(str(source_path))
                num_files += 1

            if num_files >= args.warning_threshold:
                for cur_path in not_displayed_files:
                    print(cur_path)
                not_displayed_files = set()
                continue

        # Confirm
        if num_files >= args.warning_threshold and not self.confirm(
            f"Move {num_files} files to '{self._dest_path}'? [y,n] "
        ):
            sys.exit(1)

    def _step5_execute_mv_commands(self) -> None:
        """Execute the mv commands."""
        args = self._require_args()
        if not args.non_interactive:
            print("Commands:")
            for cmd in self._mv_commands.values():
                print("  ", subprocess.list2cmdline(cmd))

            print()
            if not self.confirm("Execute? [y,n] "):
                sys.exit(1)

        errno = 0
        for cmd in self._mv_commands.values():
            print("[RUN]", subprocess.list2cmdline(cmd))
            try:
                subprocess.check_call(cmd)
            except subprocess.CalledProcessError as err:
                print(f"Error: {err}.", file=sys.stderr)
                errno = 1

        if errno:
            sys.exit(errno)

    def is_tracked_by_git(self, path: str | os.PathLike[str]) -> bool:
        """Return True if 'path' is being tracked by Git."""
        path = Path(path)

        try:
            cmd = [
                "git",
                "-C",
                str(self.get_git_toplevel(path)),
                "ls-files",
                "--error-unmatch",
                str(path.absolute()),
            ]
        except GitError:
            return False

        cwd = path
        if path.is_file():
            cwd = path.parent.absolute()

        try:
            subprocess.check_call(
                cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, cwd=cwd
            )
        except subprocess.CalledProcessError:
            return False

        return True

    def get_git_toplevel(self, path: str | os.PathLike[str]) -> Path:
        """Return the top-level Git directory of 'path'."""
        path = Path(path)
        err_str = f"{self.exe_name}: The file is not in a Git directory: '{path}'"

        if not path.exists():
            raise GitError(err_str)

        path = path.absolute()

        cwd = path.parent if path.is_file() else path

        cmd = ["git", "rev-parse", "--show-toplevel"]
        try:
            output = subprocess.check_output(
                cmd,
                stderr=subprocess.DEVNULL,
                cwd=cwd,
            )
        except subprocess.CalledProcessError as err:
            raise GitError(err_str) from err

        try:
            git_repo_path = Path(output.splitlines()[0].decode())
        except IndexError as err:
            raise GitError(err_str) from err

        if not git_repo_path.exists():
            raise GitError(err_str)

        return git_repo_path

    @staticmethod
    def confirm(prompt: str) -> bool:
        """Prompt the user for confirmation."""
        while True:
            try:
                answer = input(prompt)
                if answer.lower() not in ["y", "n"]:
                    continue

                if answer.lower() == "y":
                    break

                return False
            except KeyboardInterrupt:
                print()
                sys.exit(1)

        return True


def command_line_interface() -> None:
    """Command line interface."""
    smartmv = Smartmv()
    try:
        smartmv.main()
    except PermissionError as err:
        print("Error: ", str(err), file=sys.stderr)
        sys.exit(1)
