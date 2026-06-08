import asyncio
import os
import time
import ctypes
from ctypes import wintypes
from typing import Optional, Dict, List, Callable
import psutil
from winpty import PtyProcess
from phone_cmd_control.config import config, get_resolved_data_dir
from phone_cmd_control.logging_setup import logger, log_audit, disable_console_logging
from phone_cmd_control.terminal.job_object import WindowsJobObject
from phone_cmd_control.terminal.output_buffer import OutputBuffer
from phone_cmd_control.terminal.command_tracker import CommandTracker
from phone_cmd_control.terminal.command_wrapper import CommandWrapper

# Windows Console Constants & Structs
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


class TerminalSession:
    def __init__(self, session_id: str = "term-1", mode: str = "pty", target_pid: Optional[int] = None, target_hwnd: Optional[int] = None):
        self.session_id = session_id
        self.mode = mode  # pty | attach
        self.target_pid = target_pid
        self.target_hwnd = target_hwnd
        
        self.status = "starting"  # starting, idle, running, interactive, exited, error, restarting
        
        self.created_at = time.time()
        self.last_attached_at = time.time()
        self.working_directory = os.path.abspath(os.path.expandvars(config.terminal.initial_directory))
        
        self.cols = config.terminal.cols
        self.rows = config.terminal.rows
        
        self.active_command_id: Optional[str] = None
        self.active_command_text: Optional[str] = None
        self.active_command_start_time: float = 0.0
        self.active_command_temp_file: Optional[str] = None
        
        # Buffer and tracking
        self.output_buffer = OutputBuffer(max_bytes=config.terminal.output_buffer_bytes)
        self.session_marker = os.urandom(8).hex()
        self.command_tracker = CommandTracker(session_marker=self.session_marker)
        
        # Temp dir for complex scripts
        self.tmp_dir = os.path.join(get_resolved_data_dir(), "tmp")
        self.command_wrapper = CommandWrapper(session_marker=self.session_marker, tmp_dir=self.tmp_dir)
        
        # PTY refs
        self.pty: Optional[PtyProcess] = None
        self.shell_pid: Optional[int] = None
        self.job_object: Optional[WindowsJobObject] = None
        
        # Attach mode refs
        self.h_in = None
        self.h_out = None
        
        # Broadcast/callback lists
        self.on_output_callbacks: List[Callable[[bytes], None]] = []
        self.on_status_callbacks: List[Callable[[dict], None]] = []
        
        # Command tracker setup
        self.command_tracker.set_callbacks(
            on_started=self._on_command_started,
            on_finished=self._on_command_finished
        )
        
        self.read_task: Optional[asyncio.Task] = None

    def start(self):
        logger.info(f"Starting terminal session {self.session_id} in {self.mode} mode...")
        try:
            if self.mode == "attach":
                self._start_attach()
            else:
                self._start_pty()
        except Exception as e:
            logger.error(f"Failed to start terminal session: {e}", exc_info=True)
            self.status = "error"
            self.cleanup()
            log_audit("terminal_session_start", success=False, details={"error": str(e), "mode": self.mode})
            raise

    def _start_pty(self):
        # Create Job Object to manage process tree
        self.job_object = WindowsJobObject(f"PhoneCmdControl_{self.session_id}")
        
        # Spawn shell in ConPTY
        env = os.environ.copy()
        if config.terminal.utf8_code_page:
            env["COMSPEC_UTF8"] = "1"
            
        cmdline = f"{config.terminal.shell} {' '.join(config.terminal.shell_args)}"
        self.pty = PtyProcess.spawn(
            cmdline,
            dimensions=(self.rows, self.cols),
            env=env,
            cwd=self.working_directory
        )
        
        self.shell_pid = getattr(self.pty, "pid", None) or self.pty.fileno()
        logger.info(f"Shell spawned with PID {self.shell_pid}")
        
        if self.shell_pid:
            self.job_object.assign_process(self.shell_pid)
            
        if config.terminal.utf8_code_page:
            self.pty.write("chcp 65001 > nul\r")
            
        self.status = "idle"
        self.read_task = asyncio.create_task(self._read_loop_pty())
        
        log_audit("terminal_session_start", success=True, details={"pid": self.shell_pid, "mode": "pty"})
        self._notify_status()

    def _start_attach(self):
        if not self.target_pid:
            raise ValueError("Target PID must be specified for attach mode.")
            
        kernel32 = ctypes.windll.kernel32
        
        # Disable console logging before attaching to the target console.
        disable_console_logging()

        # 1. Detach from any current console
        kernel32.FreeConsole()
        
        # 2. Attach to the target process's console
        logger.info(f"Attaching to console of PID {self.target_pid}...")
        if not kernel32.AttachConsole(self.target_pid):
            err = kernel32.GetLastError()
            # If we are already attached or error 5 (Access Denied)
            if err != 5: 
                raise PermissionError(f"Failed to attach to console of PID {self.target_pid}. Error: {err}")
        
        logger.info(f"Opening console handles for PID {self.target_pid}")
        
        # 3. Open CONIN$ & CONOUT$ handles
        self.h_in = kernel32.CreateFileW(
            "CONIN$",
            GENERIC_READ | GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            0,
            None
        )
        if self.h_in == -1 or not self.h_in:
            err = kernel32.GetLastError()
            raise PermissionError(f"Failed to open CONIN$. Error: {err}")
            
        self.h_out = kernel32.CreateFileW(
            "CONOUT$",
            GENERIC_READ | GENERIC_WRITE,
            FILE_SHARE_READ | FILE_SHARE_WRITE,
            None,
            OPEN_EXISTING,
            0,
            None
        )
        if self.h_out == -1 or not self.h_out:
            err = kernel32.GetLastError()
            kernel32.CloseHandle(self.h_in)
            self.h_in = None
            raise PermissionError(f"Failed to open CONOUT$. Error: {err}")
            
        # Get dimensions
        info = CONSOLE_SCREEN_BUFFER_INFO()
        res = kernel32.GetConsoleScreenBufferInfo(self.h_out, ctypes.byref(info))
        if res:
            self.cols = info.srWindow.Right - info.srWindow.Left + 1
            self.rows = info.srWindow.Bottom - info.srWindow.Top + 1
            
        self.status = "interactive"
        self.read_task = asyncio.create_task(self._read_loop_attach())
        
        log_audit("terminal_session_start", success=True, details={"pid": self.target_pid, "mode": "attach"})
        self._notify_status()

    async def _read_loop_pty(self):
        loop = asyncio.get_running_loop()
        try:
            while self.status not in ("exited", "error"):
                text = await loop.run_in_executor(None, self.pty.read)
                if not text:
                    logger.info("PTY returned empty string. Closing read loop.")
                    break
                    
                data = text.encode("utf-8", errors="replace")
                stripped_data, state_changed = self.command_tracker.handle_output(data)
                
                if stripped_data:
                    self.output_buffer.append(stripped_data)
                    for callback in self.on_output_callbacks:
                        try:
                            callback(stripped_data)
                        except Exception as e:
                            logger.error(f"Error in on_output_callback: {e}")
                            
                if state_changed:
                    self._notify_status()
                    
        except Exception as e:
            logger.error(f"Exception in terminal read loop: {e}", exc_info=True)
            if self.status not in ("exited", "restarting"):
                self.status = "error"
        finally:
            if self.status not in ("restarting", "exited"):
                self.status = "exited"
                self.cleanup(from_task=True)
            self._notify_status()

    async def _read_loop_attach(self):
        kernel32 = ctypes.windll.kernel32
        last_screen_text = ""
        poll_interval = 0.05
        consecutive_no_change = 0
        
        try:
            while self.status not in ("exited", "error"):
                if not self.target_pid or not psutil.pid_exists(self.target_pid):
                    logger.info(f"Target process PID {self.target_pid} exited. Closing loop.")
                    break
                    
                # Read screen details
                info = CONSOLE_SCREEN_BUFFER_INFO()
                res = kernel32.GetConsoleScreenBufferInfo(self.h_out, ctypes.byref(info))
                if not res:
                    break
                    
                width = info.srWindow.Right - info.srWindow.Left + 1
                height = info.srWindow.Bottom - info.srWindow.Top + 1
                
                if width != self.cols or height != self.rows:
                    self.cols = width
                    self.rows = height
                    self._notify_status()
                    
                # Single big block read instead of loop-reading line-by-line
                total_chars = width * height
                line_buf = ctypes.create_unicode_buffer(total_chars)
                read_len = wintypes.DWORD(0)
                coord = COORD(0, info.srWindow.Top)
                
                res = kernel32.ReadConsoleOutputCharacterW(
                    self.h_out,
                    line_buf,
                    total_chars,
                    coord,
                    ctypes.byref(read_len)
                )
                
                lines = []
                if res:
                    # slice to actual read length, replace null bytes with spaces, and partition by width
                    val = line_buf[:read_len.value].replace('\x00', ' ')
                    for i in range(0, len(val), width):
                        lines.append(val[i:i+width])
                        
                screen_text = "\n".join(lines)
                cursor_x = info.dwCursorPosition.X
                cursor_y = info.dwCursorPosition.Y
                
                # Check for changes
                state_key = f"{screen_text}|{cursor_x}|{cursor_y}"
                if state_key != last_screen_text:
                    last_screen_text = state_key
                    consecutive_no_change = 0
                    poll_interval = 0.05
                    
                    # ANSI Repaint sequence
                    ansi_parts = [b"\x1b[2J\x1b[H"]
                    for line in lines:
                        # Replace trailing spacing with newline
                        ansi_parts.append(line.encode("utf-8", errors="replace") + b"\r\n")
                        
                    # Place cursor (1-indexed relative to top of viewport)
                    cursor_y_relative = cursor_y - info.srWindow.Top
                    ansi_parts.append(f"\x1b[{cursor_y_relative + 1};{cursor_x + 1}H".encode("utf-8"))
                    
                    data = b"".join(ansi_parts)
                    self.output_buffer.append(data)
                    
                    for callback in self.on_output_callbacks:
                        try:
                            callback(data)
                        except Exception as e:
                            logger.error(f"Error in on_output_callback: {e}")
                else:
                    consecutive_no_change += 1
                    # If there was recent keyboard input, keep polling fast (e.g. within 1 second)
                    if time.time() - getattr(self, "_last_input_time", 0.0) < 1.0:
                        poll_interval = 0.05
                        consecutive_no_change = 0
                    elif consecutive_no_change > 10:
                        poll_interval = min(0.5, poll_interval + 0.05)
                            
                await asyncio.sleep(poll_interval)
                
        except Exception as e:
            logger.error(f"Exception in attached read loop: {e}", exc_info=True)
        finally:
            self.status = "exited"
            self.cleanup(from_task=True)
            self._notify_status()

    def write_raw(self, text: str):
        if self.status in ("exited", "error"):
            raise RuntimeError("Terminal session is not running.")
            
        if self.mode == "attach":
            self._last_input_time = time.time()
            if not self.h_in:
                raise RuntimeError("Attached input handle CONIN$ is invalid.")
                
            # Filter special translated keys
            if text == "\x1b[A":
                self._write_vk_to_console(0x26)  # VK_UP
            elif text == "\x1b[B":
                self._write_vk_to_console(0x28)  # VK_DOWN
            elif text == "\x1b[C":
                self._write_vk_to_console(0x27)  # VK_RIGHT
            elif text == "\x1b[D":
                self._write_vk_to_console(0x25)  # VK_LEFT
            else:
                self._write_string_to_console(text)
        else:
            if not self.pty:
                raise RuntimeError("Terminal session is not running.")
            if self.status == "idle":
                self.status = "interactive"
                self._notify_status()
            self.pty.write(text)

    def _write_vk_to_console(self, vk_code: int, control_state: int = 0):
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        
        rec_down = INPUT_RECORD()
        rec_down.EventType = KEY_EVENT
        rec_down.Event.KeyEvent.bKeyDown = True
        rec_down.Event.KeyEvent.wRepeatCount = 1
        rec_down.Event.KeyEvent.wVirtualKeyCode = vk_code
        rec_down.Event.KeyEvent.wVirtualScanCode = user32.MapVirtualKeyW(vk_code, 0)
        rec_down.Event.KeyEvent.UnicodeChar = '\x00'
        rec_down.Event.KeyEvent.dwControlKeyState = control_state
        
        rec_up = INPUT_RECORD()
        rec_up.EventType = KEY_EVENT
        rec_up.Event.KeyEvent.bKeyDown = False
        rec_up.Event.KeyEvent.wRepeatCount = 1
        rec_up.Event.KeyEvent.wVirtualKeyCode = vk_code
        rec_up.Event.KeyEvent.wVirtualScanCode = rec_down.Event.KeyEvent.wVirtualScanCode
        rec_up.Event.KeyEvent.UnicodeChar = '\x00'
        rec_up.Event.KeyEvent.dwControlKeyState = control_state
        
        events = (INPUT_RECORD * 2)(rec_down, rec_up)
        written = wintypes.DWORD(0)
        kernel32.WriteConsoleInputW(self.h_in, events, 2, ctypes.byref(written))

    def _write_string_to_console(self, text: str):
        kernel32 = ctypes.windll.kernel32
        user32 = ctypes.windll.user32
        
        for char in text:
            vk_code = 0
            control_state = 0
            
            if char == "\r" or char == "\n":
                vk_code = 0x0D  # VK_RETURN
                char = "\r"
            elif char == "\x08" or char == "\x7f":
                vk_code = 0x08  # VK_BACK
                char = "\x08"
            elif char == "\t":
                vk_code = 0x09  # VK_TAB
            elif char == "\x1b":
                vk_code = 0x1B  # VK_ESCAPE
            else:
                vk = user32.VkKeyScanW(ord(char))
                if vk != -1:
                    vk_code = vk & 0xFF
                    shift_state = (vk >> 8) & 0xFF
                    if shift_state & 1:
                        control_state |= 0x0010  # SHIFT_PRESSED
                        
            rec_down = INPUT_RECORD()
            rec_down.EventType = KEY_EVENT
            rec_down.Event.KeyEvent.bKeyDown = True
            rec_down.Event.KeyEvent.wRepeatCount = 1
            rec_down.Event.KeyEvent.wVirtualKeyCode = vk_code
            rec_down.Event.KeyEvent.wVirtualScanCode = user32.MapVirtualKeyW(vk_code, 0)
            rec_down.Event.KeyEvent.UnicodeChar = char
            rec_down.Event.KeyEvent.dwControlKeyState = control_state
            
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
            kernel32.WriteConsoleInputW(self.h_in, events, 2, ctypes.byref(written))

    def write_managed_command(self, command_id: str, command_text: str):
        if self.mode == "attach":
            raise RuntimeError("Managed commands are not supported in Console Attach mode.")
            
        if self.status in ("exited", "error") or not self.pty:
            raise RuntimeError("Terminal session is not running.")
            
        if self.active_command_id:
            raise RuntimeError("A managed command is already executing.")
            
        self.active_command_id = command_id
        self.active_command_text = command_text
        self.active_command_start_time = time.time()
        self.status = "running"
        self._notify_status()
        
        wrapped_input, temp_file = self.command_wrapper.wrap(command_id, command_text)
        self.active_command_temp_file = temp_file
        self.command_tracker.reset_for_command(command_id)
        self.pty.write(wrapped_input)

    def send_signal(self, signal: str):
        if self.mode == "attach":
            if signal == "ctrl_c":
                self._write_vk_to_console(0x03, 0)  # write Ctrl+C
            return
            
        if not self.pty:
            return
            
        if signal == "ctrl_c":
            logger.info("Sending Ctrl+C signal to terminal session.")
            log_audit("terminal_signal", success=True, details={"signal": "ctrl_c"})
            self.pty.write("\x03")
            if self.status == "running":
                self.status = "interrupting"
                self._notify_status()
        elif signal == "ctrl_break":
            logger.info("Sending Ctrl+Break signal.")
            self.pty.write("\x03")
        else:
            logger.warning(f"Unknown signal: {signal}")

    def resize(self, cols: int, rows: int):
        if self.mode == "attach":
            # Size follows the attached window, user cannot resize it from the client
            return
            
        if not self.pty:
            return
            
        cols = max(20, min(cols, 240))
        rows = max(5, min(rows, 100))
        
        self.cols = cols
        self.rows = rows
        
        try:
            self.pty.setwinsize(rows, cols)
            logger.info(f"Resized terminal to cols={cols}, rows={rows}")
            self._notify_status()
        except Exception as e:
            logger.error(f"Failed to resize terminal: {e}")

    def _on_command_started(self, command_id: str):
        pass

    def _on_command_finished(self, command_id: str, exit_code: int, work_dir: str):
        self.working_directory = work_dir
        self.active_command_id = None
        self.status = "idle"
        
        if self.active_command_temp_file:
            self.command_wrapper.cleanup_temp_file(self.active_command_temp_file)
            self.active_command_temp_file = None
            
        self._notify_status()

    def cleanup(self, from_task: bool = False):
        logger.info(f"Cleaning up terminal session processes (from_task={from_task})...")
        kernel32 = ctypes.windll.kernel32
        
        # Mark as exited to inform loops to stop
        self.status = "exited"
        
        # If external cleanup is requested, cancel the task first and let the task's finally block
        # perform the physical handle release to prevent C-level Access Violations.
        if self.read_task and not from_task:
            logger.info("Deferring physical handle cleanup to task cancellation.")
            self.read_task.cancel()
            return

        if self.h_in:
            try:
                kernel32.CloseHandle(self.h_in)
            except Exception:
                pass
            self.h_in = None
            
        if self.h_out:
            try:
                kernel32.CloseHandle(self.h_out)
            except Exception:
                pass
            self.h_out = None
            
        if self.mode == "attach":
            # NOTE: Removed FreeConsole/AllocConsole to preserve console context.
            pass
                
        if self.job_object:
            try:
                self.job_object.close()
            except Exception as e:
                logger.error(f"Error closing Job Object: {e}")
            self.job_object = None
            
        if self.pty:
            try:
                self.pty.terminate()
            except Exception:
                pass
            self.pty = None
            
        self.shell_pid = None
        self.active_command_id = None
        if self.active_command_temp_file:
            self.command_wrapper.cleanup_temp_file(self.active_command_temp_file)
            self.active_command_temp_file = None
            
        self.read_task = None
            
    def restart(self):
        logger.info("Restarting terminal session...")
        self.status = "restarting"
        self._notify_status()
        
        self.cleanup()
        self.output_buffer.clear()
        
        # Reset back to pty mode on restart by default
        self.mode = "pty"
        self.target_pid = None
        
        self.start()

    def get_summary(self) -> dict:
        duration = 0
        if self.status in ("running", "interrupting") and self.active_command_start_time > 0:
            duration = int((time.time() - self.active_command_start_time) * 1000)
            
        return {
            "sessionId": self.session_id,
            "status": self.status,
            "mode": self.mode,
            "targetPid": self.target_pid,
            "shellPid": self.shell_pid or self.target_pid,
            "workingDirectory": self.working_directory,
            "cols": self.cols,
            "rows": self.rows,
            "activeCommandId": self.active_command_id,
            "activeCommandText": self.active_command_text,
            "activeCommandDurationMs": duration,
            "currentOutputSequence": self.output_buffer.current_sequence,
            "createdAt": int(self.created_at * 1000),
            "lastAttachedAt": int(self.last_attached_at * 1000)
        }

    def register_callbacks(self, on_output: Callable[[bytes], None], on_status: Callable[[dict], None]):
        self.on_output_callbacks.append(on_output)
        self.on_status_callbacks.append(on_status)

    def _notify_status(self):
        summary = self.get_summary()
        for callback in self.on_status_callbacks:
            try:
                callback(summary)
            except Exception as e:
                logger.error(f"Error in on_status_callback: {e}")
