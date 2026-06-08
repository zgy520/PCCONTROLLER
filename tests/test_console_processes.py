import os
import sys
import types
from unittest import mock

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from phone_cmd_control.terminal.manager import TerminalSessionManager


class FakeUser32:
    def EnumWindows(self, callback, lParam):
        return 0


class FakeWindowUser32:
    def __init__(self, titles=None, class_name="PseudoConsoleWindow"):
        self.titles = titles or ["C:\\Windows\\System32\\cmd.exe - agy"]
        self.class_name = class_name
        self.index = 0

    def GetClassNameW(self, hwnd, buffer, size):
        buffer.value = self.class_name
        return len(buffer.value)

    def GetWindowTextW(self, hwnd, buffer, size):
        buffer.value = self.titles[self.index]
        return len(buffer.value)

    def GetWindowThreadProcessId(self, hwnd, pid_ref):
        pid_ref._obj.value = 7777
        return 1

    def EnumWindows(self, callback, lParam):
        for _ in range(len(self.titles)):
            callback(self.index, lParam)
            self.index += 1
        return 1


def test_get_console_processes_includes_windows_terminal_hosted_cmd_windows():
    fake_user32 = FakeWindowUser32(
        [
            "C:\\Windows\\System32\\cmd.exe - agy",
            "C:\\Windows\\System32\\powershell.exe -NoLogo"
        ],
        class_name="PseudoConsoleWindow"
    )

    with mock.patch("ctypes.windll.user32", fake_user32), \
         mock.patch("psutil.process_iter", return_value=[]):
        results = TerminalSessionManager().get_console_processes()

    assert len(results) == 2
    assert {item["pid"] for item in results} == {7777}
    assert {item["title"] for item in results} == {
        "agy - C:\\Windows\\System32\\cmd.exe",
        "C:\\Windows\\System32\\powershell.exe -NoLogo"
    }


def test_get_console_processes_filters_out_non_console_shells():
    fake_user32 = FakeUser32()

    fake_processes = [
        types.SimpleNamespace(info={"pid": 9001, "name": "python.exe", "cmdline": ["python.exe", "-c", "print('hello')"]}),
        types.SimpleNamespace(info={"pid": 9002, "name": "cmd.exe", "cmdline": ["cmd.exe", "/k"]}),
    ]

    with mock.patch("ctypes.windll.user32", fake_user32), \
         mock.patch("psutil.process_iter", return_value=fake_processes):
        results = TerminalSessionManager().get_console_processes()

    assert results == []
    assert all(item["class"] != "SubprocessConsole" for item in results)


if __name__ == "__main__":
    test_get_console_processes_includes_windows_terminal_hosted_cmd_windows()
    test_get_console_processes_filters_out_non_console_shells()
    print("test_get_console_processes_includes_windows_terminal_hosted_cmd_windows: PASS")
    print("test_get_console_processes_filters_out_non_console_shells: PASS")
