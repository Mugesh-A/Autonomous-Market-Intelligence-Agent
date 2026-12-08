"""Literal searches over local Markdown. All subprocess arguments are constructed here."""
import fnmatch
import os
import re
import shlex
import shutil
import stat
import subprocess
from pathlib import Path, PureWindowsPath

from config import KB, MAX_FILE_BYTES


class Sandbox:
    def __init__(self, trace=lambda _: None):
        self.trace = trace
        self.native = os.name == "posix" and all(shutil.which(t) for t in ("grep", "find", "head"))

    def _path(self, value, directory=False):
        p = Path(value)
        win = PureWindowsPath(value)
        if (not value or p.is_absolute() or win.anchor or ".." in p.parts
                or any(c in value for c in "\\:\x00") or any(ord(c) < 32 for c in value)):
            raise ValueError("Expected a relative knowledge-base path.")
        target = KB / p
        current = KB
        for part in ("", *p.parts):
            current = current / part
            info = current.lstat()
            if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & 1024:
                raise ValueError("Links and reparse points are excluded.")
        if not target.resolve().is_relative_to(KB):
            raise ValueError("Outside knowledge base.")
        if directory and target.is_dir():
            return target
        if (not stat.S_ISREG(info.st_mode) or target.suffix != ".md"
                or info.st_size > MAX_FILE_BYTES or info.st_nlink > 1):
            raise ValueError("Expected a regular Markdown file up to 256 KiB.")
        return target

    def _files(self, folder):
        for base, dirs, files in os.walk(folder):
            dirs[:] = sorted(d for d in dirs if self._allowed_dir(Path(base) / d))
            for name in sorted(files):
                if name.endswith(".md"):
                    try:
                        yield self._path((Path(base) / name).relative_to(KB).as_posix())
                    except (OSError, ValueError):
                        continue

    def _allowed_dir(self, p):
        try:
            return self._path(p.relative_to(KB).as_posix(), directory=True).is_dir()
        except (OSError, ValueError):
            return False

    def _command(self, args):
        self.trace(shlex.join(args))
        return subprocess.run([shutil.which(args[0]) or args[0], *args[1:]], cwd=KB, shell=False,
                              stdin=subprocess.DEVNULL, capture_output=True,
                              timeout=5, env={**os.environ, "LC_ALL": "C"})

    def run_find(self, filename_pattern):
        if not 1 <= len(filename_pattern) <= 100 or any(c in filename_pattern for c in "/\\\x00\n"):
            raise ValueError("Expected a short filename glob.")
        root = self._path(".", directory=True)
        names = []
        if self.native:
            args = ["find", ".", "-type", "f", "-name", "*.md", "-name", filename_pattern, "-print0"]
            result = self._command(args)
            if result.returncode:
                raise ValueError("find failed")
            for raw in sorted(filter(None, result.stdout.split(b"\0"))):
                try:
                    names.append(self._path(os.fsdecode(raw)).relative_to(KB).as_posix())
                except (ValueError, OSError):
                    continue
                if len(names) == 15:
                    break
        else:
            self.trace(f"Python pathlib/fnmatch: find {filename_pattern!r}")
            for p in self._files(root):
                if fnmatch.fnmatchcase(p.name, filename_pattern):
                    names.append(p.relative_to(KB).as_posix())
                    if len(names) == 15:
                        break
        return "\n".join(names) or "No files."

    def run_grep(self, pattern, path="."):
        if not 1 <= len(pattern) <= 120 or any(c in pattern for c in "\x00\r\n"):
            raise ValueError("Expected a short, single-line literal.")
        target = self._path(path, directory=True)
        matches = []
        regex = re.compile(re.escape(pattern), re.I | re.ASCII)
        if not self.native:
            self.trace(f"Python re: literal grep {pattern!r} in {path!r}")
        for p in self._files(target) if target.is_dir() else [target]:
            rel = p.relative_to(KB).as_posix()
            if self.native:
                proc = self._command(["grep", "-ainF", "-m", str(15-len(matches)), "--", pattern, "./"+rel])
                if proc.returncode not in (0, 1):
                    raise ValueError("grep failed")
                lines = proc.stdout.decode("utf-8", "replace").splitlines()
            else:
                lines = (f"{i}:{line.rstrip()}" for i, line in enumerate(
                    p.read_text(encoding="utf-8", errors="replace").splitlines(), 1) if regex.search(line))
            for line in lines:
                matches.append(f"{rel}:{line[:350]}")
                if len(matches) == 15:
                    return "\n".join(matches)
        return "\n".join(matches) or "No matches."

    def read_markdown_file(self, filepath, start_line=1, end_line=80):
        p = self._path(filepath)
        if not 1 <= start_line <= end_line <= MAX_FILE_BYTES:
            raise ValueError("Invalid 1-based inclusive line range.")
        last = min(end_line, start_line + 79)
        if self.native:
            proc = self._command(["head", "-n", str(last), "--", "./"+p.relative_to(KB).as_posix()])
            if proc.returncode:
                raise ValueError("head failed")
            data = proc.stdout.decode("utf-8", "replace")
        else:
            self.trace(f"Python pathlib: read {filepath!r} lines {start_line}-{last}")
            data = p.read_text(encoding="utf-8", errors="replace")
        return "\n".join(line[:500] for line in data.splitlines()[start_line-1:last]) or "No lines."


_default = Sandbox()
run_grep = _default.run_grep
run_find = _default.run_find
read_markdown_file = _default.read_markdown_file
