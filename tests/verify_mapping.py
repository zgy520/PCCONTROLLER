import ctypes
import os
import psutil

def main():
    user32 = ctypes.windll.user32
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    
    mapping = {} # Title -> Shell PID

    def enum_callback(hwnd, lParam):
        class_name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_name, 256)
        
        if class_name.value == "PseudoConsoleWindow":
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, 512)
            
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            
            # Find children of this OpenConsole process
            try:
                proc = psutil.Process(pid.value)
                for child in proc.children():
                    if child.name().lower() in ("cmd.exe", "powershell.exe", "pwsh.exe"):
                        mapping[title.value] = child.pid
                        print(f"Matched: Title='{title.value}' -> Shell PID={child.pid} (via OpenConsole {pid.value})")
            except:
                pass
        return True

    user32.EnumWindows(WNDENUMPROC(enum_callback), 0)
    
    print("\nFinal Mapping discovered:")
    for t, p in mapping.items():
        print(f"  '{t}' -> {p}")

if __name__ == "__main__":
    main()
