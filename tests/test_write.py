import ctypes
from ctypes import wintypes
import sys
import time

# Windows Constants & Structs
GENERIC_READ = 0x80000000
GENERIC_WRITE = 0x40000000
FILE_SHARE_READ = 0x00000001
FILE_SHARE_WRITE = 0x00000002
OPEN_EXISTING = 3

KEY_EVENT = 0x0001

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

class KEY_EVENT_RECORD(ctypes.Structure):
    _fields_ = [
        ("bKeyDown", wintypes.BOOL),
        ("wRepeatCount", wintypes.WORD),
        ("wVirtualKeyCode", wintypes.WORD),
        ("wVirtualScanCode", wintypes.WORD),
        ("UnicodeChar", ctypes.c_wchar),
        ("dwControlKeyState", wintypes.DWORD)
    ]

class INPUT_RECORD_UNION(ctypes.Union):
    _fields_ = [
        ("KeyEvent", KEY_EVENT_RECORD)
    ]

class INPUT_RECORD(ctypes.Structure):
    _fields_ = [
        ("EventType", wintypes.WORD),
        ("Event", INPUT_RECORD_UNION)
    ]

def write_string_to_console(h_in, text: str):
    kernel32 = ctypes.windll.kernel32
    user32 = ctypes.windll.user32
    
    for char in text:
        vk = user32.VkKeyScanW(ord(char))
        vk_code = vk & 0xFF if vk != -1 else 0
        shift_state = (vk >> 8) & 0xFF if vk != -1 else 0
        
        # Determine control key state (like shift)
        control_state = 0
        if shift_state & 1:
            control_state |= 0x0010  # SHIFT_PRESSED
            
        # Key Down
        rec_down = INPUT_RECORD()
        rec_down.EventType = KEY_EVENT
        rec_down.Event.KeyEvent.bKeyDown = True
        rec_down.Event.KeyEvent.wRepeatCount = 1
        rec_down.Event.KeyEvent.wVirtualKeyCode = vk_code
        rec_down.Event.KeyEvent.wVirtualScanCode = user32.MapVirtualKeyW(vk_code, 0)
        rec_down.Event.KeyEvent.UnicodeChar = char
        rec_down.Event.KeyEvent.dwControlKeyState = control_state
        
        # Key Up
        rec_up = INPUT_RECORD()
        rec_up.EventType = KEY_EVENT
        rec_up.Event.KeyEvent.bKeyDown = False
        rec_up.Event.KeyEvent.wRepeatCount = 1
        rec_up.Event.KeyEvent.wVirtualKeyCode = vk_code
        rec_up.Event.KeyEvent.wVirtualScanCode = rec_down.Event.KeyEvent.wVirtualScanCode
        rec_up.Event.KeyEvent.UnicodeChar = char
        rec_up.Event.KeyEvent.dwControlKeyState = control_state
        
        events = (INPUT_RECORD * 2)(rec_down, rec_up)
        written = wintypes.DWORD(0)
        
        kernel32.WriteConsoleInputW(h_in, events, 2, ctypes.byref(written))

def test_write(pid: int, command: str):
    command = command.replace("\\r", "\r").replace("\\n", "\n")
    kernel32 = ctypes.windll.kernel32
    
    kernel32.FreeConsole()
    
    res = kernel32.AttachConsole(pid)
    if not res:
        print(f"Failed to AttachConsole. Error: {kernel32.GetLastError()}")
        return
        
    print(f"Attached to PID {pid}!")
    
    # Open CONIN$
    h_in = kernel32.CreateFileW(
        "CONIN$",
        GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        0,
        None
    )
    if h_in == -1 or not h_in:
        print(f"Failed to open CONIN$. Error: {kernel32.GetLastError()}")
        kernel32.FreeConsole()
        return
        
    # Open CONOUT$
    h_out = kernel32.CreateFileW(
        "CONOUT$",
        GENERIC_READ | GENERIC_WRITE,
        FILE_SHARE_READ | FILE_SHARE_WRITE,
        None,
        OPEN_EXISTING,
        0,
        None
    )
    
    print(f"Writing command to console: {command!r}")
    write_string_to_console(h_in, command)
    
    # Wait for execution and read screen
    time.sleep(1.0)
    
    # Read screen buffer size
    info = CONSOLE_SCREEN_BUFFER_INFO()
    kernel32.GetConsoleScreenBufferInfo(h_out, ctypes.byref(info))
    width = info.srWindow.Right - info.srWindow.Left + 1
    
    # Read last 5 lines around the cursor
    cursor_y = info.dwCursorPosition.Y
    start_y = max(0, cursor_y - 4)
    
    print("\n--- Screen changes ---")
    for r in range(start_y, cursor_y + 1):
        coord = COORD(0, r)
        line_buf = ctypes.create_unicode_buffer(width)
        read_len = wintypes.DWORD(0)
        kernel32.ReadConsoleOutputCharacterW(h_out, line_buf, width, coord, ctypes.byref(read_len))
        # Safely print ASCII equivalent to avoid encoding crashes
        print(f"{r:02d}: {line_buf.value.encode('ascii', errors='replace').decode('ascii')}")
    print("----------------------\n")
    
    kernel32.CloseHandle(h_in)
    kernel32.CloseHandle(h_out)
    kernel32.FreeConsole()

if __name__ == "__main__":
    if len(sys.argv) < 3:
        print("Usage: python test_write.py <pid> <command_string>")
        sys.exit(1)
    test_write(int(sys.argv[1]), sys.argv[2])
