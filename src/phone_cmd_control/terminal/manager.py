import os
import json
import time
from typing import Dict, List, Optional
from phone_cmd_control.config import config, get_resolved_data_dir
from phone_cmd_control.logging_setup import logger, log_audit
from phone_cmd_control.terminal.session import TerminalSession

class TerminalSessionManager:
    def __init__(self):
        self.session: Optional[TerminalSession] = None
        self.controller_device_id: Optional[str] = None
        self.last_controller_activity: float = 0.0
        
        self.data_dir = get_resolved_data_dir()
        self.history_filepath = os.path.join(self.data_dir, "state", "command_history.json")
        self.history: List[dict] = []
        self._load_history()

    def _load_history(self):
        if not os.path.exists(self.history_filepath):
            self.history = []
            return
        try:
            with open(self.history_filepath, "r", encoding="utf-8") as f:
                self.history = json.load(f)
        except Exception as e:
            logger.error(f"Failed to load command history: {e}")
            self.history = []

    def _save_history(self):
        try:
            os.makedirs(os.path.dirname(self.history_filepath), exist_ok=True)
            with open(self.history_filepath, "w", encoding="utf-8") as f:
                json.dump(self.history, f, indent=2, ensure_ascii=False)
        except Exception as e:
            logger.error(f"Failed to save command history: {e}")

    def get_or_create_session(self) -> TerminalSession:
        if self.session is None:
            self.session = TerminalSession("term-1")
            self.session.start()
            
            # Setup session hooks for command logging
            self.session.command_tracker.started_callback = self._on_session_command_started
            self.session.command_tracker.finished_callback = self._on_session_command_finished
            
        return self.session

    def get_console_processes(self) -> List[dict]:
        import ctypes
        import psutil
        user32 = ctypes.windll.user32
        kernel32 = ctypes.windll.kernel32
        results = []
        
        # Build set of self, ancestor, and descendant PIDs to filter them out
        ancestor_pids = {os.getpid()}
        try:
            curr = psutil.Process()
            for ancestor in curr.ancestors():
                ancestor_pids.add(ancestor.pid)
            for descendant in curr.children(recursive=True):
                ancestor_pids.add(descendant.pid)
        except Exception:
            pass
        if hasattr(os, "getppid"):
            try:
                ancestor_pids.add(os.getppid())
            except Exception:
                pass

        # 1. Collect all visible Windows Terminal (Cascadia) titles
        cascadia_titles = set()
        WNDENUMPROC = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)
        def enum_callback(hwnd, lParam):
            class_name = ctypes.create_unicode_buffer(256)
            user32.GetClassNameW(hwnd, class_name, 256)
            if class_name.value == "CASCADIA_HOSTING_WINDOW_CLASS":
                title = ctypes.create_unicode_buffer(512)
                user32.GetWindowTextW(hwnd, title, 512)
                if title.value:
                    cascadia_titles.add(title.value)
            return True
        user32.EnumWindows(WNDENUMPROC(enum_callback), 0)

        # Helper to get title by attaching
        def _get_title(pid):
            kernel32.FreeConsole()
            t = None
            if kernel32.AttachConsole(pid):
                buf = ctypes.create_unicode_buffer(512)
                if kernel32.GetConsoleTitleW(buf, 512):
                    t = buf.value
                kernel32.FreeConsole()
            return t

        # 2. Scan for real shell processes and try to match titles
        shell_names = {"cmd.exe", "powershell.exe", "pwsh.exe"}
        for proc in psutil.process_iter(['pid', 'name', 'cmdline']):
            try:
                pid = proc.info['pid']
                name = proc.info['name']
                cmdline = proc.info['cmdline']
                if not name or name.lower() not in shell_names or pid in ancestor_pids:
                    continue
                
                # --- NEW FILTERING LOGIC ---
                # Check parents: If the process is a child of VS Code, skip it (common source of noise)
                try:
                    p_proc = psutil.Process(pid)
                    is_ide = False
                    for parent in p_proc.ancestors():
                        if parent.name().lower() in ("code.exe", "vscode.exe", "pycharm64.exe", "idea64.exe"):
                            is_ide = True
                            break
                    if is_ide:
                        continue
                except:
                    pass

                discovered_title = _get_title(pid)
                
                # --- FURTHER REFINED FILTERING ---
                if discovered_title:
                    t_low = discovered_title.lower()
                    # 1. 过滤掉纯路径标题（如 C:\Windows\System32\cmd.exe）
                    # 这些通常是后台静默执行的脚本或未命名的默认标签页
                    if t_low == "c:\\windows\\system32\\cmd.exe" or \
                       t_low == "c:\\windows\\system32\\windowspowershell\\v1.0\\powershell.exe" or \
                       t_low.endswith("\\pwsh.exe"):
                        continue
                    
                    # 2. 过滤掉标题仅为文件名的情况
                    if t_low == name.lower():
                        continue
                # ---------------------------

                display_title = discovered_title
                if not display_title:
                    # In Windows Terminal, the shell itself might not have a title if it's just a background process
                    continue
                
                results.append({
                    "pid": pid,
                    "title": display_title,
                    "class": "SubprocessConsole",
                    "is_ancestor": False
                })
            except (psutil.NoSuchProcess, psutil.AccessDenied, psutil.ZombieProcess):
                continue
        
        # 3. Restore our own console so print() works in the caller
        kernel32.AttachConsole(0xFFFFFFFF)

        def _normalize_title(title: str) -> str:
            title = " ".join(title.split())
            if " - " not in title:
                return title
            parts = [p.strip() for p in title.split(" - ")]
            if len(parts) >= 2:
                if ":" in parts[0] or "\\" in parts[0] or "/" in parts[0]:
                    return " - ".join(parts[1:] + [parts[0]])
            return title

        for entry in results:
            entry["title"] = _normalize_title(entry["title"])

        results.sort(key=lambda item: (
            str(item.get("title", "")).lower(),
            item.get("pid", 0),
        ))

        return results

    def attach_to_process(self, pid: int, hwnd: Optional[int] = None) -> TerminalSession:
        logger.info(f"Requested to attach to console process PID {pid} (HWND {hwnd})")
        if self.session:
            self.session.cleanup()
            self.session = None
            
        self.session = TerminalSession("term-1", mode="attach", target_pid=pid, target_hwnd=hwnd)
        self.session.start()
        
        self.session.command_tracker.started_callback = self._on_session_command_started
        self.session.command_tracker.finished_callback = self._on_session_command_finished
        
        from phone_cmd_control.web.ws_control import register_session_broadcasts
        from phone_cmd_control.web.ws_terminal import register_terminal_broadcasts
        register_session_broadcasts(self.session)
        register_terminal_broadcasts(self.session)
        
        log_audit("terminal_session_attach", success=True, details={"pid": pid})
        return self.session

    def detach(self) -> TerminalSession:
        logger.info("Requested to detach and restore default PTY session.")
        if self.session:
            self.session.cleanup()
            self.session = None
            
        session = self.get_or_create_session()
        
        from phone_cmd_control.web.ws_control import register_session_broadcasts
        from phone_cmd_control.web.ws_terminal import register_terminal_broadcasts
        register_session_broadcasts(session)
        register_terminal_broadcasts(session)
        
        log_audit("terminal_session_detach", success=True)
        return session

    def check_controller_timeout(self):
        """
        Releases the controller lock if the current controller has been inactive for too long.
        """
        if not self.controller_device_id:
            return

        inactive_dur = time.time() - self.last_controller_activity
        if inactive_dur > config.control.controller_release_seconds:
            logger.info(f"Controller {self.controller_device_id} inactive for {inactive_dur:.1f}s. Releasing control lock.")
            log_audit("control_lock_timeout", device_id=self.controller_device_id)
            self.controller_device_id = None

    def request_control(self, device_id: str) -> bool:
        self.check_controller_timeout()
        
        if not self.controller_device_id:
            self.controller_device_id = device_id
            self.last_controller_activity = time.time()
            logger.info(f"Device {device_id} successfully acquired control lock.")
            log_audit("control_acquire", device_id=device_id, success=True)
            return True
            
        if self.controller_device_id == device_id:
            self.last_controller_activity = time.time()
            return True
            
        logger.info(f"Device {device_id} requested control, but lock is held by {self.controller_device_id}")
        log_audit("control_acquire", device_id=device_id, success=False, details={"held_by": self.controller_device_id})
        return False

    def release_control(self, device_id: str):
        if self.controller_device_id == device_id:
            self.controller_device_id = None
            logger.info(f"Device {device_id} released control lock.")
            log_audit("control_release", device_id=device_id)

    def keep_alive(self, device_id: str):
        if self.controller_device_id == device_id:
            self.last_controller_activity = time.time()

    def get_role(self, device_id: str) -> str:
        self.check_controller_timeout()
        if self.controller_device_id == device_id:
            return "controller"
        return "viewer"

    def submit_command(self, device_id: str, command_text: str) -> dict:
        """
        Submits a command to be executed in the terminal session.
        Returns a dict representing the initiated command.
        """
        session = self.get_or_create_session()
        
        # Check permissions
        role = self.get_role(device_id)
        if config.control.single_controller and role != "controller":
            raise PermissionError("TERMINAL_NOT_CONTROLLER")
            
        command_id = f"cmd-{int(time.time() * 1000)}-{os.urandom(2).hex()}"

        if session.mode == "attach":
            # In attach mode, command acts as a direct raw keystroke injection + Return key
            history_item = {
                "commandId": command_id,
                "commandText": command_text,
                "submittedAt": int(time.time() * 1000),
                "startedAt": int(time.time() * 1000),
                "finishedAt": int(time.time() * 1000),
                "status": "succeeded",
                "exitCode": 0,
                "durationMs": 0,
                "workingDirectoryBefore": session.working_directory,
                "workingDirectoryAfter": session.working_directory
            }
            self.history.append(history_item)
            if len(self.history) > config.terminal.command_history_limit:
                self.history.pop(0)
            self._save_history()
            
            session.write_raw(command_text + "\r")
            log_audit("command_submit", device_id=device_id, details={"command_id": command_id, "command": command_text, "mode": "attach"})
            return history_item

        if session.status == "running":
            raise RuntimeError("COMMAND_ALREADY_RUNNING")
            
        # Save placeholder history item
        history_item = {
            "commandId": command_id,
            "commandText": command_text,
            "submittedAt": int(time.time() * 1000),
            "startedAt": 0,
            "finishedAt": 0,
            "status": "starting",
            "exitCode": -1,
            "durationMs": 0,
            "workingDirectoryBefore": session.working_directory,
            "workingDirectoryAfter": session.working_directory
        }
        
        # Append to history
        self.history.append(history_item)
        if len(self.history) > config.terminal.command_history_limit:
            self.history.pop(0)
        self._save_history()
        
        # Execute in session
        session.write_managed_command(command_id, command_text)
        
        log_audit("command_submit", device_id=device_id, details={"command_id": command_id, "command": command_text, "mode": "pty"})
        return history_item

    def _on_session_command_started(self, command_id: str):
        # Update history
        for item in self.history:
            if item["commandId"] == command_id:
                item["startedAt"] = int(time.time() * 1000)
                item["status"] = "running"
                break
        self._save_history()

    def _on_session_command_finished(self, command_id: str, exit_code: int, work_dir: str):
        # Update history
        for item in self.history:
            if item["commandId"] == command_id:
                now = int(time.time() * 1000)
                item["finishedAt"] = now
                item["durationMs"] = now - item["startedAt"] if item["startedAt"] > 0 else 0
                item["exitCode"] = exit_code
                item["workingDirectoryAfter"] = work_dir
                item["status"] = "succeeded" if exit_code == 0 else "failed"
                break
        self._save_history()

    def get_history(self) -> List[dict]:
        return self.history

    def shutdown(self):
        if self.session:
            self.session.cleanup()
            self.session = None
        self.controller_device_id = None
        logger.info("Terminal session manager shut down.")

# Global instance
session_manager_instance = TerminalSessionManager()
