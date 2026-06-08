import os
import sys

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "src")))

from phone_cmd_control.terminal.manager import session_manager_instance


def main() -> None:
    processes = session_manager_instance.get_console_processes()
    if not processes:
        print("No console processes found.")
        return
        
    print(f"{'PID':<8} {'Class':<30} {'Window Title'}")
    print("-" * 80)
    for item in processes:
        pid = item.get("pid", "")
        cls = item.get("class", "")
        title = item.get("title", "")
        print(f"{pid:<8} {cls:<30} {title}")


if __name__ == "__main__":
    main()
