import ctypes
import os
import psutil

def main():
    user32 = ctypes.windll.user32
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    
    def get_proc_info(pid):
        try:
            p = psutil.Process(pid)
            return f"{p.name()} ({pid})"
        except:
            return f"Unknown ({pid})"

    def enum_callback(hwnd, lParam):
        class_name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_name, 256)
        if class_name.value == "CASCADIA_HOSTING_WINDOW_CLASS":
            title = ctypes.create_unicode_buffer(512)
            user32.GetWindowTextW(hwnd, title, 512)
            pid = ctypes.c_ulong()
            user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
            print(f"\nFound Cascadia Window: {hwnd} | Title: {title.value} | PID: {get_proc_info(pid.value)}")
            
            def child_callback(child_hwnd, _):
                c_class = ctypes.create_unicode_buffer(256)
                user32.GetClassNameW(child_hwnd, c_class, 256)
                c_pid = ctypes.c_ulong()
                user32.GetWindowThreadProcessId(child_hwnd, ctypes.byref(c_pid))
                print(f"  Child HWND: {child_hwnd} | Class: {c_class.value} | PID: {get_proc_info(c_pid.value)}")
                return True
                
            user32.EnumChildWindows(hwnd, WNDENUMPROC(child_callback), 0)
        return True

    user32.EnumWindows(WNDENUMPROC(enum_callback), 0)

if __name__ == "__main__":
    main()
