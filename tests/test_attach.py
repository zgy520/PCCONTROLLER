import ctypes
from ctypes import wintypes
import sys

# Windows Constants & Structs
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3

class COORD(ctypes.Structure):
    _fields_ = [("X", ctypes.c_short), ("Y", ctypes.c_short)]

class SMALL_RECT(ctypes.Structure):
    _fields_ = [
        ("Left", ctypes.c_short),
        ("Top", ctypes.c_short),
        ("Right", ctypes.c_short),
        ("Bottom", ctypes.c_short)
    ]

class CONSOLE_SCREEN_BUFFER_INFO(ctypes.Structure):
    _fields_ = [
        ("dwSize", COORD),
        ("dwCursorPosition", COORD),
        ("wAttributes", ctypes.c_ushort),
        ("srWindow", SMALL_RECT),
        ("dwMaximumWindowSize", COORD)
    ]

def test_attach(pid: int):
    kernel32 = ctypes.windll.kernel32
    
    # 1. Free current console if any
    kernel32.FreeConsole()
    
    # 2. Attach to target console
    res = kernel32.AttachConsole(pid)
    if not res:
        err = kernel32.GetLastError()
        print(f"Failed to AttachConsole to PID {pid}. Error: {err}")
        return
        
    print(f"Successfully attached to console of PID {pid}!")
    
    # 3. Open CONOUT$ handle
    h_out = kernel32.CreateFileW(
        "CONOUT$",
        GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        0,
        None
    )
    if h_out == -1 or not h_out:
        err = kernel32.GetLastError()
        print(f"Failed to open CONOUT$. Error: {err}")
        kernel32.FreeConsole()
        return
        
    # 4. Get screen buffer info
    info = CONSOLE_SCREEN_BUFFER_INFO()
    res = kernel32.GetConsoleScreenBufferInfo(h_out, ctypes.byref(info))
    if not res:
        err = kernel32.GetLastError()
        print(f"Failed to GetConsoleScreenBufferInfo. Error: {err}")
        kernel32.CloseHandle(h_out)
        kernel32.FreeConsole()
        return
        
    cols = info.dwSize.X
    rows = info.dwSize.Y
    width = info.srWindow.Right - info.srWindow.Left + 1
    height = info.srWindow.Bottom - info.srWindow.Top + 1
    
    print(f"Buffer Size: {cols}x{rows}, Window Size: {width}x{height}")
    print(f"Cursor Position: ({info.dwCursorPosition.X}, {info.dwCursorPosition.Y})")
    
    # 5. Read console screen buffer (visible area)
    lines = []
    for r in range(info.srWindow.Top, info.srWindow.Bottom + 1):
        coord = COORD(0, r)
        line_buf = ctypes.create_unicode_buffer(width)
        read_len = wintypes.DWORD(0)
        res = kernel32.ReadConsoleOutputCharacterW(
            h_out,
            line_buf,
            width,
            coord,
            ctypes.byref(read_len)
        )
        if res:
            lines.append(line_buf.value)
            
    print("\n--- Console Screen Capture ---")
    for i, line in enumerate(lines):
        print(f"{i:02d}: {line}")
    print("------------------------------\n")
    
    # Clean up
    kernel32.CloseHandle(h_out)
    kernel32.FreeConsole()

if __name__ == "__main__":
    if len(sys.argv) < 2:
        print("Usage: python test_attach.py <pid>")
        sys.exit(1)
    test_attach(int(sys.argv[1]))
