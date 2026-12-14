"""Capture the Mini World game client and replay short Windows QA inputs."""

from __future__ import annotations

import argparse
import ctypes as c
from ctypes import wintypes as w
import json
import math
import os
from pathlib import Path
import re
import sys
import time

from mw_cli import find_launcher_dir


GAME_EXE = "minigameapp.exe"
KEYS = {"ESC": 0x1B, "ESCAPE": 0x1B, "SPACE": 0x20, "SHIFT": 0x10, **{f"F{i}": 0x6F+i for i in range(1, 13)}}


def key_code(value):
    name = value.upper()
    if name in KEYS:
        return KEYS[name]
    if len(name) == 1 and ("A" <= name <= "Z" or "0" <= name <= "9"):
        return ord(name)
    result = int(value, 0)
    if not 1 <= result <= 254:
        raise ValueError(f"Invalid virtual-key code: {value}")
    return result


def seconds(value):
    length = float(value)
    if not math.isfinite(length) or not 0 <= length <= 45:
        raise ValueError("Input duration must be between 0 and 45 seconds")
    return length


def parse_action(value):
    name, _, argument = value.partition(":")
    if name in {"key", "double"}:
        return name, (key_code(argument),)
    if name == "hold":
        keys, duration = argument.rsplit(",", 1)
        return name, (tuple(key_code(key) for key in keys.split("+")), seconds(duration))
    if name == "wait":
        return name, (seconds(argument),)
    if name in {"look", "click"}:
        x, y = map(int, argument.split(","))
        return name, (x, y)
    if name == "expect-color":
        x, y, r, g, b, tolerance = map(int, argument.split(","))
        if not all(0 <= component <= 255 for component in (r,g,b,tolerance)):
            raise ValueError("Expected color components and tolerance must be in 0..255")
        return name, (x,y,r,g,b,tolerance)
    raise ValueError(f"Unknown action: {value}")


def active_map(log):
    content = Path(log).read_text(encoding="utf-8", errors="replace")
    matches = list(re.finditer(r"World create! map_id:\s*(\d+)", content))
    if not matches:
        return None
    current = matches[-1]
    modern = "World::World::create" in content or "Release Sandbox System End!" in content
    last_close = content.rfind("Release Sandbox System End!" if modern else "ReleaseInstance")
    return current[1] if current.start() > last_close else None


class Desktop:
    def __init__(self):
        if os.name != "nt":
            raise RuntimeError("The game-window helper requires Windows with a desktop session")
        self.user = c.WinDLL("user32", use_last_error=True)
        self.kernel = c.WinDLL("kernel32", use_last_error=True)
        self.callback_type = c.WINFUNCTYPE(w.BOOL, w.HWND, w.LPARAM)
        u,k = self.user,self.kernel
        signatures = (
            (u.GetForegroundWindow, [], w.HWND),
            (u.GetWindowThreadProcessId, [w.HWND, c.POINTER(w.DWORD)], w.DWORD),
            (u.EnumWindows, [self.callback_type, w.LPARAM], w.BOOL),
            (u.IsWindowVisible, [w.HWND], w.BOOL),
            (u.IsIconic, [w.HWND], w.BOOL),
            (u.GetWindowTextLengthW, [w.HWND], c.c_int),
            (u.GetWindowTextW, [w.HWND, w.LPWSTR, c.c_int], c.c_int),
            (u.GetClientRect, [w.HWND, c.POINTER(w.RECT)], w.BOOL),
            (u.ClientToScreen, [w.HWND, c.POINTER(w.POINT)], w.BOOL),
            (u.ShowWindow, [w.HWND, c.c_int], w.BOOL),
            (u.BringWindowToTop, [w.HWND], w.BOOL),
            (u.SetForegroundWindow, [w.HWND], w.BOOL),
            (u.AttachThreadInput, [w.DWORD,w.DWORD,w.BOOL], w.BOOL),
            (k.GetCurrentThreadId, [], w.DWORD),
            (k.OpenProcess, [w.DWORD,w.BOOL,w.DWORD], w.HANDLE),
            (k.QueryFullProcessImageNameW, [w.HANDLE,w.DWORD,w.LPWSTR,c.POINTER(w.DWORD)], w.BOOL),
            (k.CloseHandle, [w.HANDLE], w.BOOL),
        )
        for function, arguments, output in signatures:
            function.argtypes, function.restype = arguments, output
        aware = getattr(u, "SetProcessDpiAwarenessContext", None)
        if aware is not None:
            aware.argtypes, aware.restype = [w.HANDLE], w.BOOL
        if aware is None or not aware(c.c_void_p(-4)):
            u.SetProcessDPIAware()

    def process_name(self, pid):
        handle = self.kernel.OpenProcess(0x1000, False, pid)
        if not handle:
            return None
        try:
            size = w.DWORD(32768)
            path = c.create_unicode_buffer(size.value)
            if not self.kernel.QueryFullProcessImageNameW(handle, 0, path, c.byref(size)):
                return None
            return Path(path.value).name.casefold()
        finally:
            self.kernel.CloseHandle(handle)

    def windows(self, pid=None):
        results = []
        names = {}
        u = self.user

        @self.callback_type
        def visit(hwnd, unused):
            owner = w.DWORD()
            u.GetWindowThreadProcessId(hwnd, c.byref(owner))
            length = u.GetWindowTextLengthW(hwnd)
            if length and u.IsWindowVisible(hwnd) and (pid is None or owner.value == pid):
                if owner.value not in names:
                    names[owner.value] = self.process_name(owner.value)
                if names[owner.value] == GAME_EXE:
                    title = c.create_unicode_buffer(length+1)
                    u.GetWindowTextW(hwnd, title, len(title))
                    results.append({"hwnd": hwnd, "pid": owner.value, "title": title.value})
            return True

        u.EnumWindows(visit, 0)
        return results

    def foreground(self, hwnd):
        if self.user.GetForegroundWindow() != hwnd:
            raise RuntimeError("Mini World is not in the foreground. Focus the game window or use --activate.")

    def activate(self, hwnd):
        u = self.user
        if u.GetForegroundWindow() == hwnd and not u.IsIconic(hwnd):
            return
        current = self.kernel.GetCurrentThreadId()
        threads = {u.GetWindowThreadProcessId(h, None) for h in (u.GetForegroundWindow(), hwnd) if h}
        attached = [thread for thread in threads-{0,current} if u.AttachThreadInput(current, thread, True)]
        try:
            if u.IsIconic(hwnd):
                u.ShowWindow(hwnd, 9)
            u.BringWindowToTop(hwnd)
            u.SetForegroundWindow(hwnd)
        finally:
            for thread in attached:
                u.AttachThreadInput(current, thread, False)
        time.sleep(.3)
        self.foreground(hwnd)

    def client_box(self, hwnd):
        u = self.user
        self.foreground(hwnd)
        rect, origin = w.RECT(), w.POINT(0, 0)
        if not u.GetClientRect(hwnd, c.byref(rect)) or not u.ClientToScreen(hwnd, c.byref(origin)):
            raise c.WinError(c.get_last_error())
        if u.IsIconic(hwnd) or rect.right <= 0 or rect.bottom <= 0:
            raise RuntimeError("Mini World client area is empty or minimized")
        return origin.x, origin.y, origin.x+rect.right, origin.y+rect.bottom

    def capture(self, hwnd):
        try:
            from PIL import ImageGrab
        except ImportError as error:
            raise RuntimeError("Client capture requires Pillow") from error

        box = self.client_box(hwnd)
        image = ImageGrab.grab(bbox=box, all_screens=True).convert("RGB")
        if self.client_box(hwnd) != box:
            raise RuntimeError("Mini World moved while the frame was being captured")
        return image, box

    def keys(self, hwnd, codes, duration):
        u = self.user
        held = []
        try:
            for vk in codes:
                self.foreground(hwnd)
                u.keybd_event(vk, 0, 0, 0)
                held.append(vk)
            time.sleep(duration)
        finally:
            for vk in reversed(held):
                u.keybd_event(vk, 0, 2, 0)
        self.foreground(hwnd)

    def run(self, hwnd, name, values):
        u = self.user
        self.foreground(hwnd)
        if name == "click":
            x,y = values
            left,top,right,bottom = self.client_box(hwnd)
            if not (0 <= x < right-left and 0 <= y < bottom-top):
                raise ValueError(f"Click is outside the current client area: {(x,y)}")
            if not u.SetCursorPos(left+x, top+y):
                raise c.WinError(c.get_last_error())
            self.foreground(hwnd)
            u.mouse_event(2, 0, 0, 0, 0)
            try:
                time.sleep(.07)
            finally:
                u.mouse_event(4, 0, 0, 0, 0)
        elif name in {"key", "double"}:
            for _ in range(2 if name == "double" else 1):
                self.keys(hwnd, values, .065)
                time.sleep(.095)
        elif name == "hold":
            self.keys(hwnd, *values)
        elif name == "look":
            dx,dy = values
            for i in range(20):
                self.foreground(hwnd)
                point = w.POINT()
                if not u.GetCursorPos(c.byref(point)):
                    raise c.WinError(c.get_last_error())
                x = point.x + (i+1)*dx//20 - i*dx//20
                y = point.y + (i+1)*dy//20 - i*dy//20
                if not u.SetCursorPos(x,y):
                    raise c.WinError(c.get_last_error())
                time.sleep(.016)
        elif name == "wait":
            time.sleep(values[0])
        else:
            x,y,r,g,b,tolerance = values
            image,_ = self.capture(hwnd)
            if not (0 <= x < image.width and 0 <= y < image.height):
                raise ValueError("Color probe is outside the client area")
            patch = image.crop((max(0,x-4), max(0,y-4), min(image.width,x+5), min(image.height,y+5)))
            pixels = patch.get_flattened_data() if hasattr(patch, "get_flattened_data") else patch.getdata()
            matches = sum(max(abs(i-j) for i,j in zip(pixel,(r,g,b))) <= tolerance for pixel in pixels)
            if matches * 3 < patch.width * patch.height:
                raise RuntimeError(f"The expected UI color is absent near {(x,y)}. Take a fresh screenshot before clicking.")
        if name not in {"wait", "expect-color"}:
            time.sleep(.45 if name == "click" else .25)
        self.foreground(hwnd)


def parser():
    root = argparse.ArgumentParser(description=__doc__)
    sub = root.add_subparsers(dest="command", required=True)
    sub.add_parser("windows", help="List running Mini World client windows and PIDs")
    for name in ("capture", "run"):
        action = sub.add_parser(name)
        action.add_argument("--pid", type=int)
        action.add_argument("--output", type=Path, required=name == "capture")
        action.add_argument("--activate", action="store_true", help="Bring the selected client to the foreground")
        action.add_argument("--expect-map", help="Require the current map ID from GameApp.log")
        action.add_argument("--log", type=Path)
        if name == "run":
            action.add_argument("actions", nargs="+", help="e.g. hold:W,1.2 look:120,-20 wait:1")
    return root


def main(argv=None):
    args = parser().parse_args(argv)
    try:
        actions = [parse_action(token) for token in getattr(args, "actions", [])]
        desktop = Desktop()
        windows = desktop.windows(getattr(args, "pid", None))
        if args.command == "windows":
            print(json.dumps(windows, ensure_ascii=False, indent=2))
            return 0
        if len(windows) != 1:
            raise RuntimeError(f"Expected one game window. Use windows to identify its PID. Found {len(windows)}.")
        target = windows[0]
        hwnd = target["hwnd"]
        log = args.log
        if args.expect_map and log is None:
            launcher = find_launcher_dir()
            if launcher is None:
                raise RuntimeError("Supply --log to verify the active map")
            log = launcher / "GameApp.log"

        def verify_expected():
            if args.expect_map and active_map(log) != args.expect_map.removeprefix("w"):
                raise RuntimeError(f"The active map is not the requested map {args.expect_map}")

        verify_expected()
        if args.activate:
            desktop.activate(hwnd)
        box = desktop.client_box(hwnd)
        for name, values in actions:
            verify_expected()
            desktop.run(hwnd, name, values)
        if args.output:
            verify_expected()
            image, box = desktop.capture(hwnd)
            args.output.parent.mkdir(parents=True, exist_ok=True)
            image.save(args.output, quality=94)
        print(json.dumps({**target, "client_box": box, "output": str(args.output) if args.output else None},
                         ensure_ascii=False))
        return 0
    except (OSError, RuntimeError, ValueError) as error:
        print(f"[ERR] {error}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
