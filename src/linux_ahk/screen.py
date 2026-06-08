# src/linux_ahk/screen.py
import os
import re
import shutil
import tempfile
import time
import zlib

from .base import LinuxAHKBase


class Screen(LinuxAHKBase):
    """AutoHotkey-style pixel/screen reading for Linux (X11)."""

    def __init__(self, *, check_deps: bool = True):
        if check_deps:
            self._check_dependency("import")

    # ── Core Private Helpers ───────────────────────────────────────────────

    @property
    def _im_compare_cmd(self) -> list[str]:
        """
        Returns the correct ImageMagick compare command.
        IM v7 uses 'magick compare', IM v6 uses just 'compare'.
        """
        if self._has_magick:
            return ["magick", "compare"]
        return ["compare"]

    @property
    def _has_magick(self) -> bool:
        """Checks if ImageMagick v7 ('magick' binary) is installed."""
        return shutil.which("magick") is not None

    def _capture_region(
        self,
        x: int,
        y: int,
        width: int,
        height: int,
        win_id: int | None = None,
    ) -> bytes | None:
        """
        Captures a screen region as raw RGBA bytes using ImageMagick.

        If win_id is provided, captures relative to that window, ignoring
        overlapping windows. Otherwise, captures from the root screen.
        """
        if width <= 0 or height <= 0:
            return None

        window_target = hex(win_id) if win_id is not None else "root"

        cmd = [
            "import",
            "-window",
            window_target,
            "-crop",
            f"{width}x{height}+{x}+{y}",
            "-depth",
            "8",
            "rgba:-",
        ]
        result = self._run(cmd, binary=True)

        if result.returncode != 0:
            return None

        # Explicitly narrow the union type for Pyright
        stdout = result.stdout
        if isinstance(stdout, str):
            return None

        expected_size = width * height * 4
        if len(stdout) < expected_size:
            return None

        return stdout[:expected_size]

    def _parse_color(self, color_str: str) -> tuple[int, int, int]:
        """Parses a hex color string (e.g., '0xFF0000' or '#FF0000') to RGB."""
        clean = color_str.lstrip("#").lstrip("0x").lstrip("0X")
        if len(clean) != 6:
            raise ValueError(f"Invalid color format: {color_str}")

        r = int(clean[0:2], 16)
        g = int(clean[2:4], 16)
        b = int(clean[4:6], 16)
        return (r, g, b)

    def _color_match(
        self,
        r1: int,
        g1: int,
        b1: int,
        r2: int,
        g2: int,
        b2: int,
        variation: int,
    ) -> bool:
        """Checks if two RGB colors match within a given variation."""
        if variation <= 0:
            return r1 == r2 and g1 == g2 and b1 == b2

        return (
            abs(r1 - r2) <= variation
            and abs(g1 - g2) <= variation
            and abs(b1 - b2) <= variation
        )

    def _get_xrandr_monitors(self) -> list[dict[str, int]]:
        """Parses xrandr output to get detailed monitor geometries."""
        result = self._run(["xrandr", "--query"])
        if result.returncode != 0:
            return []

        monitors: list[dict[str, int]] = []
        # Match lines like: HDMI-0 connected primary 1920x1080+0+0
        pattern = re.compile(
            r"^\S+\s+connected(?:\s+primary)?\s+(\d+)x(\d+)\+(\d+)\+(\d+)"
        )

        for line in result.stdout.splitlines():
            match = pattern.match(line)
            if match:
                w_str, h_str, x_str, y_str = match.groups()
                if (
                    w_str is not None
                    and h_str is not None
                    and x_str is not None
                    and y_str is not None
                ):
                    monitors.append(
                        {
                            "width": int(w_str),
                            "height": int(h_str),
                            "x": int(x_str),
                            "y": int(y_str),
                        }
                    )

        return monitors

    # ══════════════════════════════════════════════════════════════════════
    #  PIXEL FUNCTIONS
    # ══════════════════════════════════════════════════════════════════════

    def pixel_get_color(self, x: int, y: int, win_id: int | None = None) -> str:
        """
        Retrieves the color of the pixel at the specified coordinates.

        Args:
            x: X coordinate.
            y: Y coordinate.
            win_id: If provided, coordinates are relative to this window,
                    and the capture ignores overlapping windows.

        Returns:
            The color as a hex string (e.g., '0xFF0000' for red).

        Mirrors AHK PixelGetColor.
        """
        data = self._capture_region(x, y, 1, 1, win_id=win_id)
        if data is None or len(data) < 4:
            return "0x000000"

        r, g, b, _ = data[0], data[1], data[2], data[3]
        return f"0x{r:02X}{g:02X}{b:02X}"

    def pixel_search(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        color: str,
        variation: int = 0,
        win_id: int | None = None,
    ) -> tuple[int, int] | None:
        """
        Searches a region of the screen for a pixel of the specified color.

        Args:
            x1: Left X coordinate of the search area.
            y1: Top Y coordinate of the search area.
            x2: Right X coordinate of the search area.
            y2: Bottom Y coordinate of the search area.
            color: Hex color to search for (e.g., '0xFF0000').
            variation: Allowed variation per R/G/B channel (0-255).
            win_id: If provided, searches within this window only.

        Returns:
            A tuple of (X, Y) coordinates if found, else None.

        Mirrors AHK PixelSearch.
        """
        left = min(x1, x2)
        top = min(y1, y2)
        right = max(x1, x2)
        bottom = max(y1, y2)

        width = right - left + 1
        height = bottom - top + 1

        data = self._capture_region(left, top, width, height, win_id=win_id)
        if data is None:
            return None

        tr, tg, tb = self._parse_color(color)

        # Iterate through the raw RGBA byte array (4 bytes per pixel)
        for y in range(height):
            for x in range(width):
                idx = (y * width + x) * 4
                r, g, b = data[idx], data[idx + 1], data[idx + 2]

                if self._color_match(r, g, b, tr, tg, tb, variation):
                    # Translate back to screen/window coordinates
                    return (left + x, top + y)

        return None

    def pixel_checksum(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        win_id: int | None = None,
    ) -> int:
        """
        Calculates a CRC-32 checksum of the pixels in a rectangular region.
        Useful for efficiently detecting if *anything* in an area has changed.

        Args:
            x1: Left X coordinate.
            y1: Top Y coordinate.
            x2: Right X coordinate.
            y2: Bottom Y coordinate.
            win_id: If provided, checks within this window only.

        Returns:
            An integer representing the CRC-32 checksum.

        Mirrors AHK PixelChecksum.
        """
        left = min(x1, x2)
        top = min(y1, y2)
        right = max(x1, x2)
        bottom = max(y1, y2)

        width = right - left + 1
        height = bottom - top + 1

        data = self._capture_region(left, top, width, height, win_id=win_id)
        if data is None:
            return 0

        return zlib.crc32(data) & 0xFFFFFFFF

    # ══════════════════════════════════════════════════════════════════════
    #  IMAGE FUNCTIONS
    # ══════════════════════════════════════════════════════════════════════

    def load_image(self, path: str) -> bytes:
        """
        Reads an image file into memory as raw bytes.
        Use this to cache an image, then pass the bytes to image_search()
        to avoid repeated disk I/O on the Python side.

        Args:
            path: Path to the image file (e.g., 'button.png').

        Returns:
            The raw bytes of the file.
        """
        with open(path, "rb") as f:
            return f.read()

    def image_search(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        image: str | bytes,
        variation: int = 0,
        grayscale: bool = False,
        win_id: int | None = None,
    ) -> tuple[int, int] | None:
        """
        Searches a region of the screen for an image.

        Args:
            x1: Left X coordinate of the search area.
            y1: Top Y coordinate of the search area.
            x2: Right X coordinate of the search area.
            y2: Bottom Y coordinate of the search area.
            image: Path to the image file (str), OR raw bytes from load_image().
            variation: Allowed color variation per R/G/B channel (0-255).
                       Maps to ImageMagick's -fuzz percentage.
            grayscale: If True, converts both screen and image to grayscale
                       before searching. Extremely useful for finding icons
                       across different UI themes (Light/Dark mode).
            win_id: If provided, searches within this window only.

        Returns:
            A tuple of (X, Y) screen coordinates of the top-left corner
            of where the image was found, else None.

        Mirrors AHK ImageSearch.
        """
        left = min(x1, x2)
        top = min(y1, y2)
        right = max(x1, x2)
        bottom = max(y1, y2)

        width = right - left + 1
        height = bottom - top + 1

        if width <= 0 or height <= 0:
            return None

        # Setup temporary files (Linux /tmp is tmpfs, so this is RAM-based)
        # We only need the paths for IM to write to, so close the FDs immediately
        haystack_fd, haystack_path = tempfile.mkstemp(suffix=".png")
        os.close(haystack_fd)

        needle_fd, needle_path = tempfile.mkstemp(suffix=".png")

        diff_fd, diff_path = tempfile.mkstemp(suffix=".png")
        os.close(diff_fd)

        window_target = hex(win_id) if win_id is not None else "root"

        try:
            # 1. Capture the haystack (screen region) directly to a temp file
            cmd_haystack = [
                "import",
                "-window",
                window_target,
                "-crop",
                f"{width}x{height}+{left}+{top}",
                haystack_path,
            ]
            res_hay = self._run(cmd_haystack)
            if res_hay.returncode != 0:
                return None

            # 2. Prepare the needle (file path or raw bytes)
            if isinstance(image, bytes):
                with os.fdopen(needle_fd, "wb") as f:
                    f.write(image)
            else:
                os.close(needle_fd)
                # If using a string path, we don't need the temp needle file
                os.remove(needle_path)
                needle_path = image

            # 3. Build ImageMagick compare command
            fuzz = (variation / 255.0) * 100.0
            cmd = self._im_compare_cmd.copy()

            if grayscale:
                cmd.extend(["-colorspace", "Gray"])

            if fuzz > 0:
                cmd.extend(["-fuzz", f"{fuzz:.2f}%"])

            cmd.extend(
                [
                    "-metric",
                    "MAE",
                    "-subimage-search",
                    haystack_path,
                    needle_path,
                    diff_path,
                ]
            )

            result = self._run(cmd)

            # IM outputs match metrics to stderr: "0.05 (5%) @ 10,20"
            # Or if not found: "0 (0) @ -1,-1"
            stderr_out = result.stderr.strip()
            match = re.search(
                r"^([\d.e+-]+)\s+\([\d.e+-]+\)\s+@\s+(-?\d+),(-?\d+)",
                stderr_out,
            )

            if match:
                x_str, y_str = match.group(2), match.group(3)
                if x_str is not None and y_str is not None:
                    match_x = int(x_str)
                    match_y = int(y_str)

                    # IM returns -1,-1 if no match is found.
                    # If coordinates are positive, it found a valid match
                    # (taking the fuzz/variation into account).
                    if match_x >= 0 and match_y >= 0:
                        return (left + match_x, top + match_y)

            return None

        finally:
            # 4. Cleanup temporary files
            if os.path.exists(haystack_path):
                os.remove(haystack_path)
            if isinstance(image, bytes) and os.path.exists(needle_path):
                os.remove(needle_path)
            if os.path.exists(diff_path):
                os.remove(diff_path)

    def screenshot(
        self,
        file_path: str,
        x: int | None = None,
        y: int | None = None,
        width: int | None = None,
        height: int | None = None,
        win_id: int | None = None,
    ) -> bool:
        """
        Takes a screenshot and saves it to a file.

        Args:
            file_path: Path to save the image (e.g., 'screen.png').
            x: Left X coordinate. If None, captures full screen/window.
            y: Top Y coordinate. If None, captures full screen/window.
            width: Width of the region. If None, captures full screen/window.
            height: Height of the region. If None, captures full screen/window.
            win_id: If provided, captures this window only.

        Returns:
            True if successful, False otherwise.
        """
        window_target = hex(win_id) if win_id is not None else "root"
        cmd = ["import", "-window", window_target]

        if all(v is not None for v in [x, y, width, height]):
            cmd.extend(["-crop", f"{width}x{height}+{x}+{y}"])

        cmd.append(file_path)
        result = self._run(cmd)
        return result.returncode == 0

    # ══════════════════════════════════════════════════════════════════════
    #  SCREEN GEOMETRY & MONITORS
    # ══════════════════════════════════════════════════════════════════════

    def get_screen_size(self) -> tuple[int, int]:
        """
        Gets the total virtual screen size (bounding box of all monitors).

        Returns:
            A tuple of (width, height).

        Mirrors AHK A_ScreenWidth / A_ScreenHeight.
        """
        result = self._run(["xdotool", "getdisplaygeometry"])
        if result.returncode == 0:
            parts = result.stdout.strip().split()
            if len(parts) >= 2:
                try:
                    return (int(parts[0]), int(parts[1]))
                except ValueError:
                    pass
        return (0, 0)

    def get_monitor_count(self) -> int:
        """
        Gets the number of connected and active monitors.

        Returns:
            The number of monitors.
        """
        return len(self._get_xrandr_monitors())

    def get_monitor_info(self, index: int = 0) -> dict[str, int]:
        """
        Gets the geometry of a specific monitor.

        Args:
            index: The zero-based index of the monitor.

        Returns:
            A dict with keys 'x', 'y', 'width', 'height'.
            Returns an empty dict if the index is out of bounds.

        Mirrors AHK SysGet MonitorWorkArea.
        """
        monitors = self._get_xrandr_monitors()
        if 0 <= index < len(monitors):
            return monitors[index]
        return {}

    # ══════════════════════════════════════════════════════════════════════
    #  WAIT FUNCTIONS
    # ══════════════════════════════════════════════════════════════════════

    def wait_pixel_color(
        self,
        x: int,
        y: int,
        color: str,
        timeout: float = 5,
        variation: int = 0,
        win_id: int | None = None,
    ) -> bool:
        """
        Waits until a pixel matches the specified color.

        Args:
            x: X coordinate.
            y: Y coordinate.
            color: Hex color to wait for (e.g., '0xFF0000').
            timeout: Seconds to wait before giving up.
            variation: Allowed color variation per R/G/B channel.
            win_id: If provided, monitors this window only.

        Returns:
            True if the color was found, False if timed out.
        """
        deadline = time.monotonic() + timeout
        tr, tg, tb = self._parse_color(color)

        while time.monotonic() < deadline:
            current_color = self.pixel_get_color(x, y, win_id=win_id)
            cr, cg, cb = self._parse_color(current_color)

            if self._color_match(cr, cg, cb, tr, tg, tb, variation):
                return True

            time.sleep(0.05)

        return False

    def wait_pixel_change(
        self,
        x: int,
        y: int,
        timeout: float = 5,
        win_id: int | None = None,
    ) -> bool:
        """
        Waits until a pixel changes from its current color.

        Args:
            x: X coordinate.
            y: Y coordinate.
            timeout: Seconds to wait before giving up.
            win_id: If provided, monitors this window only.

        Returns:
            True if the color changed, False if timed out.
        """
        initial_color = self.pixel_get_color(x, y, win_id=win_id)
        deadline = time.monotonic() + timeout

        while time.monotonic() < deadline:
            current_color = self.pixel_get_color(x, y, win_id=win_id)
            if current_color != initial_color:
                return True

            time.sleep(0.05)

        return False

    # ══════════════════════════════════════════════════════════════════════
    #  COLOR UTILITIES
    # ══════════════════════════════════════════════════════════════════════

    def color_to_rgb(self, hex_str: str) -> tuple[int, int, int]:
        """
        Converts a hex color string to an RGB tuple.

        Args:
            hex_str: Hex color string (e.g., '0xFF0000' or '#FF0000').

        Returns:
            A tuple of (R, G, B) integers (0-255).
        """
        return self._parse_color(hex_str)

    def rgb_to_color(self, r: int, g: int, b: int) -> str:
        """
        Converts RGB integers to a hex color string.

        Args:
            r: Red (0-255).
            g: Green (0-255).
            b: Blue (0-255).

        Returns:
            A hex color string (e.g., '0xFF0000').
        """
        return f"0x{r:02X}{g:02X}{b:02X}"
