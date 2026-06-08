# Project-Specific Agent Instructions (AGENTS.md)

This file documents the project-specific facts, tech stack, directory layouts, and execution workflows of the Phone PC Controller project to guide AI developers and agents.

---

## 💻 Tech Stack

- **Target Operating System**: Windows (strictly required due to Windows Win32 API bindings for console attachment and `winpty` dependency).
- **Backend Languages & Frameworks**:
  - **Python 3.8+**
  - **aiohttp** (v3.9.0+) - Web server and WebSocket framework.
  - **pywinpty** (v2.0.10+) - Bindings for Windows Pseudo Console (Winpty).
  - **psutil** (v5.9.0+) - Process query, ancestry traversal, system resource monitoring.
  - **pydantic** (v2.0+) & **pyyaml** (v6.0+) - Configuration parsing and validation.
  - **ctypes** - Standard library module for invoking Windows DLL APIs (`user32.dll`, `kernel32.dll`).
- **Frontend SPA**:
  - **HTML5 & CSS3** - Vanilla styling, CSS variables, dark theme with glassmorphism effects.
  - **xterm.js** - Terminal emulator component for mobile web browsers.
  - **FontAwesome & Google Fonts** - Standard Iconography and typography (Outfit, Space Grotesk).

---

## 🛠️ Development & Execution Commands

A `Makefile` is available in the root directory for executing standard tasks. The virtual environment interpreter `.venv/Scripts/python.exe` should be used.

### Running the Application
- **Start Agent**:
  ```bash
  make run
  ```
  *(Equivalently: `.venv/Scripts/python.exe -m phone_cmd_control`)*

### Process Management
- **List processes**:
  ```bash
  make ps
  ```
  *(Displays active `phone_cmd_control` Python processes, detectable console windows, and runs `tests/dump_console_processes.py`)*
- **Kill all agent instances**:
  ```bash
  make kill
  ```
- **Kill a specific process**:
  ```bash
  make kill PID=<pid>
  ```

### Testing & Verification
There is no third-party testing framework like `pytest` installed in the `.venv` by default. Instead, verification is run using individual Python test/debug scripts:
- **Import Verification**:
  ```bash
  .venv/Scripts/python.exe tests/test_imports.py
  ```
  *Verifies all module imports and third-party dependencies are available.*
- **Console List Logic Unit Test**:
  ```bash
  .venv/Scripts/python.exe tests/test_console_processes.py
  ```
  *Runs mock unit tests for `get_console_processes()`. (Note: Might fail in environments where mock setups conflict with process enumerations).*
- **Enumerate Windows Windows**:
  ```bash
  .venv/Scripts/python.exe tests/debug_windows.py
  ```
  *Lists active OS windows matching Console/Pseudo/Cascadia classes.*
- **Dump Attach-Ready Processes**:
  ```bash
  .venv/Scripts/python.exe tests/dump_console_processes.py
  ```
  *Prints PIDs and window titles that can currently be attached by the manager.*

---

## 📁 Directory Layout

- `/` (Root)
  - `config.example.yaml` - Template configuration. Users copy this to `config.yaml`.
  - `Makefile` - Development task automation.
  - `static/` - Frontend single-page application.
    - `index.html` - HTML layout.
    - `assets/` - CSS (`styles.css`, `xterm.css`) and JS (`app.js`, `xterm.js`, `xterm-addon-fit.js`).
  - `tests/` - Developer scripts for mock testing and console debugging.
  - `src/` - Backend python code.
    - `phone_cmd_control/`
      - `__init__.py` & `__main__.py` - Execution entry points.
      - `app.py` - Core application setup, startup/cleanup hooks, local IP resolution, pairing code generation loop.
      - `config.py` - Pydantic settings schema and YAML loader.
      - `logging_setup.py` - Sets up file-logging and audit-logging.
      - `actions/`
        - `registry.py` - Registering system commands.
        - `builtin.py` - Lock screen, shutdown, reboot, task manager actions.
      - `auth/`
        - `pairing.py` - Validates and pairs devices.
        - `sessions.py` - Stores session ID -> device ID mappings.
        - `trusted_devices.py` - Persists paired device identities.
        - `middleware.py` - aiohttp middleware verifying cookie session validity.
      - `monitoring/`
        - `system_stats.py` - Obtains CPU, RAM, disk, and host uptime.
      - `security/`
        - `origin.py` - Verifies client request origins and headers.
      - `terminal/`
        - `session.py` - Core terminal manager. Implements Winpty process startup, Windows Job Objects (for PTY subprocess tree cleanup), and DLL bindings (`AttachConsole`, `ReadConsoleOutputCharacterW`, `WriteConsoleInputW`) for external window interception.
        - `manager.py` - Spawns, attaches, detaches, and tracks terminal session history.
        - `job_object.py` - Windows API bindings for Job Objects to prevent process leakage.
        - `key_mapping.py` - Translates key names from the browser to Windows Virtual Key (VK) codes.
        - `output_buffer.py` - Circular byte buffer holding terminal session outputs.
        - `command_tracker.py` & `command_wrapper.py` - Command execution lifecycle hooking.
      - `web/`
        - `routes.py` - API routing definition.
        - `ws_control.py` - Heartbeat and control action WebSocket channel handler.
        - `ws_terminal.py` - Bidirectional PTY output and input character WebSocket channel handler.

---

## 📡 API & Protocol Design

### HTTP API Endpoints
All API endpoints (except `/api/pair`) require authentication via a valid `session_id` cookie.
- `POST /api/pair`: Verifies pairing code, creates session, and returns HttpOnly cookie.
- `POST /api/logout`: Revokes the active session cookie.
- `GET /api/status`: Returns host system stats, active session details, and current client role.
- `GET /api/history`: Retrieves command history.
- `POST /api/action`: Triggers a registered system action (e.g. locking screen, scheduling reboot).
- `GET /api/processes`: Lists current attachable cmd/powershell processes.
- `POST /api/attach`: Attaches the active session to an external console process by PID.
- `POST /api/detach`: Detaches from the external process and restores standard PTY.

### WebSocket Channels
- `/ws/control`: Handles live state broadcasts and heartbeat signals.
- `/ws/terminal`: Live bidirectional shell character transmission and window resize messages.

---

## 💾 Storage & State Rules

- **User Config**: Read from `config.yaml` in the root. If absent, fallback defaults defined in `phone_cmd_control/config.py` are loaded.
- **Log & Session Data Directory**: Configured via `config.app.data_dir`, defaulting to `%LOCALAPPDATA%/PhoneCmdControl`.
  - Logs are saved under `<data_dir>/logs/`.
  - Auditing info is printed/logged to `<data_dir>/audit.log`.
  - Persistent command history is stored at `<data_dir>/state/command_history.json`.

---

## 🔄 Business Workflows & Domain Logic

### 1. Pairing Authentication Workflow
1. On startup, the backend launches a background task printing a 6-digit numeric pairing code to stdout. This code regenerates every `auth.pairing_code_ttl_seconds` (default: 120s).
2. The user inputs their device name and the current pairing code.
3. The server validates the code. If matched, it saves the device ID to the trusted store, generates a session ID, and sets it as an HttpOnly cookie (`session_id`).

### 2. Single Controller Lock Workflow
- Multiple browser connections are allowed.
- First device to connect gets the `controller` role, which allows full terminal write permissions and system action executions.
- Subsequent devices are given the `viewer` role (read-only view of terminal outputs, disabled controls).
- If the controller disconnects or goes idle for `control.controller_release_seconds` (default: 30s), the role lock is released.

### 3. Console Interception (Attach Console Mode)
- **Attach**:
  1. The manager terminates the default PTY session.
  2. The process calls `FreeConsole()` to free any existing console attached to the Python agent itself.
  3. It calls `AttachConsole(target_pid)` to attach the Python process's input/output to the target process's console buffer.
  4. It calls `CreateFileW("CONOUT$", ...)` to obtain a handle to the attached console screen buffer.
- **Interacting**:
  - *Reading*: Dynamically reads characters from the active screen buffer area using `ReadConsoleOutputCharacterW` and sends them via WebSocket to the client.
  - *Writing*: Converts key names to Virtual Key Codes (`key_mapping.py`) and writes them directly to the console input buffer using `WriteConsoleInputW`.
- **Detach**:
  1. Calls `FreeConsole()` and releases handles.
  2. Spawns a new default PTY shell process (`pty` mode).
  3. Attaches to the Python agent's default output console using `AttachConsole(0xFFFFFFFF)` to restore standard operations.
