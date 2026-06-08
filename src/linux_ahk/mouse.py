# src/linux_ahk/mouse.py
import math
import time

from .base import LinuxAHKBase


class Mouse(LinuxAHKBase):
    """AutoHotkey-style mouse control for Linux (X11)."""

    # Maps AHK-style string names to xdotool/X11 button numbers
    _BUTTON_MAP = {
        "left": 1,
        "middle": 2,
        "right": 3,
        "wheelup": 4,
        "wheeldown": 5,
        "wheelleft": 6,  # Horizontal scroll
        "wheelright": 7,  # Horizontal scroll
        "x1": 8,  # Back thumb button
        "x2": 9,  # Forward thumb button
        "back": 8,  # Alias for x1
        "forward": 9,  # Alias for x2
    }

    def _resolve_button(self, button: str) -> str:
        """Resolves AHK-style button name to xdotool button number string."""
        return str(self._BUTTON_MAP.get(str(button).lower(), button))

    def _add_batch_sleep(self, batch: list[str], seconds: float):
        """Helper to append xdotool's native sleep command to a batch."""
        if seconds > 0:
            batch.extend(["sleep", str(seconds)])

    def mouse_get_pos(self) -> dict[str, int]:
        """
        Retrieves the current X and Y coordinates of the mouse cursor,
        and the ID of the window directly under the cursor.

        Returns:
            A dict with keys 'x', 'y', 'win_id'.
            Returns {'x': 0, 'y': 0, 'win_id': 0} on failure.

        Mirrors AHK MouseGetPos (coordinate and window portion).
        """
        result = self._run(["xdotool", "getmouselocation", "--shell"])
        if result.returncode != 0:
            return {"x": 0, "y": 0, "win_id": 0}

        x, y, win_id = 0, 0, 0
        for line in result.stdout.splitlines():
            if line.startswith("X="):
                try:
                    x = int(line.split("=")[1])
                except ValueError:
                    pass
            elif line.startswith("Y="):
                try:
                    y = int(line.split("=")[1])
                except ValueError:
                    pass
            elif line.startswith("WINDOW="):
                try:
                    win_id = int(line.split("=")[1])
                except ValueError:
                    pass

        return {"x": x, "y": y, "win_id": win_id}

    def mouse_get_pos_relative(self, win_id: int) -> tuple[int, int] | None:
        """
        Calculates the mouse position relative to a window's top-left corner.

        Args:
            win_id: The ID of the window to calculate relative position for.

        Returns:
            A tuple of (x, y) relative to the window, or None if the
            window geometry cannot be found.
        """
        mouse_info = self.mouse_get_pos()
        result = self._run(["xdotool", "getwindowgeometry", "--shell", str(win_id)])
        if result.returncode != 0:
            return None

        win_x, win_y = 0, 0
        for line in result.stdout.splitlines():
            if line.startswith("X="):
                try:
                    win_x = int(line.split("=")[1])
                except ValueError:
                    pass
            elif line.startswith("Y="):
                try:
                    win_y = int(line.split("=")[1])
                except ValueError:
                    pass

        return (mouse_info["x"] - win_x, mouse_info["y"] - win_y)

    def mouse_move(
        self,
        x: int,
        y: int,
        *,
        relative: bool = False,
        speed: int | None = None,
        batch: list[str] | None = None,
    ) -> bool:
        """
        Moves the mouse cursor.

        Args:
            x: Target X coordinate.
            y: Target Y coordinate.
            relative: If True, moves relative to current position.
            speed: Movement speed in pixels per second (0=instant).
            batch: If provided, appends commands to this list instead of executing.

        Mirrors AHK MouseMove.
        """
        cmd = ["mousemove"]

        if relative:
            cmd.append("relative")
            cmd.append("--")

        if speed is not None:
            cmd.extend(["--speed", str(speed)])

        cmd.extend([str(x), str(y)])

        if batch is not None:
            batch.extend(cmd)
            return True

        result = self._run(["xdotool"] + cmd)
        return result.returncode == 0

    def mouse_down(self, button: str = "left", batch: list[str] | None = None) -> bool:
        """
        Presses and holds a mouse button.

        Args:
            button: Button name (e.g., "left", "right", "x1") or number.
            batch: If provided, appends commands to this list instead of executing.

        Mirrors AHK Click Down.
        """
        cmd = ["mousedown", self._resolve_button(button)]

        if batch is not None:
            batch.extend(cmd)
            return True

        result = self._run(["xdotool"] + cmd)
        return result.returncode == 0

    def mouse_up(self, button: str = "left", batch: list[str] | None = None) -> bool:
        """
        Releases a mouse button.

        Args:
            button: Button name (e.g., "left", "right", "x1") or number.
            batch: If provided, appends commands to this list instead of executing.

        Mirrors AHK Click Up.
        """
        cmd = ["mouseup", self._resolve_button(button)]

        if batch is not None:
            batch.extend(cmd)
            return True

        result = self._run(["xdotool"] + cmd)
        return result.returncode == 0

    def mouse_click(
        self,
        button: str = "left",
        clicks: int = 1,
        *,
        x: int | None = None,
        y: int | None = None,
        down_time: float = 0.01,
        click_delay: float = 0.05,
    ) -> bool:
        """
        Clicks the mouse using modular down/up methods.

        Args:
            button: Button name (e.g., "left", "right", "x1") or number.
            clicks: Number of times to click.
            x: Optional X coordinate to move to before clicking.
            y: Optional Y coordinate to move to before clicking.
            down_time: Seconds to hold the button down (default 10ms).
            click_delay: Seconds to wait between multiple clicks (default 50ms).

        Mirrors AHK Click.
        """
        # Standard clicks are so short we don't need to batch them.
        # The subprocess overhead for 2-3 calls is negligible.
        if x is not None and y is not None:
            if not self.mouse_move(x, y):
                return False
            time.sleep(0.02)

        for _ in range(clicks):
            if not self.mouse_down(button):
                return False
            time.sleep(down_time)
            if not self.mouse_up(button):
                return False

            if clicks > 1:
                time.sleep(click_delay)

        return True

    def mouse_click_drag(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        button: str = "left",
        *,
        speed: int | None = None,
        down_time: float = 0.01,
    ) -> bool:
        """
        Clicks and drags from one coordinate to another.

        Uses modular methods with batching to preserve both
        architecture and performance.

        Args:
            x1: Starting X coordinate.
            y1: Starting Y coordinate.
            x2: Ending X coordinate.
            y2: Ending Y coordinate.
            button: Button name (e.g., "left", "right") or number.
            speed: Movement speed in pixels per second (0=instant).
            down_time: Seconds to hold the button down before moving
                       and after stopping (default 10ms).

        Mirrors AHK MouseClickDrag.
        """
        # Initialize the batch command list
        batch: list[str] = []

        # 1. Move to start position (modular method)
        self.mouse_move(x1, y1, batch=batch)
        self._add_batch_sleep(batch, 0.02)

        # 2. Press down (modular method)
        self.mouse_down(button, batch=batch)
        self._add_batch_sleep(batch, down_time)

        # 3. Calculate intermediate drag steps
        dx = x2 - x1
        dy = y2 - y1
        distance = math.hypot(dx, dy)

        step_size = 5
        steps = max(1, int(distance / step_size))

        step_delay = 0.0
        if speed is not None and speed > 0:
            total_time = distance / speed
            step_delay = total_time / steps

        # 4. Append intermediate moves using modular method
        for i in range(1, steps + 1):
            t = i / steps
            curr_x = int(x1 + dx * t)
            curr_y = int(y1 + dy * t)

            self.mouse_move(curr_x, curr_y, batch=batch)
            self._add_batch_sleep(batch, step_delay)

        self._add_batch_sleep(batch, down_time)

        # 5. Release (modular method)
        self.mouse_up(button, batch=batch)

        # 6. Execute the entire sequence in a single subprocess call
        result = self._run(["xdotool"] + batch)
        return result.returncode == 0
