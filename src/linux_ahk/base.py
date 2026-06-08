# src/linux_ahk/base.py
import shutil
import subprocess
from typing import overload


class DependencyError(EnvironmentError):
    """A required system tool is not installed."""


class TimeoutError(RuntimeError):
    """A wait operation timed out."""


class WindowNotFoundError(LookupError):
    """No window matched the given criteria."""


class LinuxAHKBase:
    """Base class providing core utility methods."""

    @staticmethod
    def _parse_int_lines(text: str) -> list[int]:
        """Parse newline-separated integers from tool output."""
        ids: list[int] = []
        for line in text.strip().splitlines():
            line = line.strip()
            if line:
                try:
                    ids.append(int(line))
                except ValueError:
                    pass
        return ids

    @staticmethod
    def _parse_first_int(text: str) -> int | None:
        """Parse the first integer from tool output."""
        for line in text.strip().splitlines():
            line = line.strip()
            if line:
                try:
                    return int(line)
                except ValueError:
                    pass
        return None

    @staticmethod
    def _check_dependency(tool_name: str) -> None:
        if not shutil.which(tool_name):
            raise DependencyError(
                f"Missing required tool: {tool_name}. "
                f"Install with:  sudo apt install {tool_name}"
            )

    @staticmethod
    @overload
    def _run(
        cmd: list[str], *, binary: bool = False
    ) -> subprocess.CompletedProcess[str]: ...

    @staticmethod
    @overload
    def _run(
        cmd: list[str], *, binary: bool = True
    ) -> subprocess.CompletedProcess[bytes]: ...

    @staticmethod
    def _run(
        cmd: list[str], *, binary: bool = False
    ) -> subprocess.CompletedProcess[str] | subprocess.CompletedProcess[bytes]:
        try:
            # If binary, we must not use text=True to avoid decoding errors
            return subprocess.run(
                cmd,
                capture_output=True,
                text=not binary,
                timeout=10,
            )
        except subprocess.TimeoutExpired as exc:
            raise TimeoutError(f"Command timed out: {' '.join(cmd)}") from exc

    @property
    def _has_wmctrl(self) -> bool:
        return shutil.which("wmctrl") is not None
