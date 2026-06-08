import ctypes
import os
import psutil

def main():
    user32 = ctypes.windll.user32
    WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
    
    ancestor_pids = {os.getpid()}
    try:
        curr = psutil.Process()
        for ancestor in curr.ancestors():
            ancestor_pids.add(ancestor.pid)
    except:
        pass

    print(f"{'HWND':<10} {'PID':<8} {'Ancestor':<10} {'Class':<30} {'Title'}")
    print("-" * 100)

    def callback(hwnd, lParam):
        class_name = ctypes.create_unicode_buffer(256)
        user32.GetClassNameW(hwnd, class_name, 256)
        
        title = ctypes.create_unicode_buffer(512)
        user32.GetWindowTextW(hwnd, title, 512)
        
        pid = ctypes.c_ulong()
        user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        
        is_ancestor = pid.value in ancestor_pids
        
        # Print everything that looks like a console
        if "Console" in class_name.value or "Pseudo" in class_name.value or "CASCADIA" in class_name.value:
            print(f"{hwnd:<10} {pid.value:<8} {str(is_ancestor):<10} {class_name.value:<30} {title.value}")
        
        return True

    user32.EnumWindows(WNDENUMPROC(callback), 0)

if __name__ == "__main__":
    main()
