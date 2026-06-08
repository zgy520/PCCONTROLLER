// Phone CMD Control Client Application
document.addEventListener("DOMContentLoaded", () => {
    
    // Core State variables
    let deviceId = localStorage.getItem("phone_cmd_device_id");
    if (!deviceId) {
        deviceId = "dev-" + Math.random().toString(36).substring(2, 15) + Math.random().toString(36).substring(2, 15);
        localStorage.setItem("phone_cmd_device_id", deviceId);
    }
    
    // Default device name based on user agent if possible
    let deviceName = localStorage.getItem("phone_cmd_device_name");
    if (!deviceName) {
        const ua = navigator.userAgent;
        if (/Android/i.test(ua)) deviceName = "Android Mobile";
        else if (/iPhone/i.test(ua)) deviceName = "iPhone Mobile";
        else deviceName = "Mobile Browser";
        localStorage.setItem("phone_cmd_device_name", deviceName);
    }
    
    let isConnected = false;
    let controlSocket = null;
    let terminalSocket = null;
    let lastOutputSequence = 0n; // Use BigInt for uint64 tracking
    let currentTerminalMode = "pty";
    let currentTerminalTargetPid = null;
    let activeCommandTimer = null;
    let activeCommandStart = 0;
    
    // Terminal settings
    let termFontSize = parseInt(localStorage.getItem("phone_cmd_font_size")) || 13;
    let terminalRole = "viewer";
    
    // UI Elements
    const pairingScreen = document.getElementById("pairing-screen");
    const consoleScreen = document.getElementById("console-screen");
    
    const deviceNameInput = document.getElementById("device-name-input");
    const pairingCodeInput = document.getElementById("pairing-code-input");
    const pairBtn = document.getElementById("pair-btn");
    const pairingError = document.getElementById("pairing-error");
    
    const cpuVal = document.getElementById("cpu-val");
    const ramVal = document.getElementById("ram-val");
    const uptimeVal = document.getElementById("uptime-val");
    const pwdVal = document.getElementById("pwd-val");
    const shellStateBadge = document.getElementById("shell-state-badge");
    const roleBadge = document.getElementById("role-badge");
    const commandTimer = document.getElementById("command-timer");
    const timerVal = document.getElementById("timer-val");
    const activeCmdBanner = document.getElementById("active-cmd-banner");
    const activeCmdText = document.getElementById("active-cmd-text");
    
    const commandInput = document.getElementById("command-input");
    const runCmdBtn = document.getElementById("run-cmd-btn");
    const interruptBtn = document.getElementById("interrupt-btn");
    const clearTermBtn = document.getElementById("clear-term-btn");
    const scrollBottomBtn = document.getElementById("scroll-bottom-btn");
    
    const historyList = document.getElementById("history-list");
    const historyDrawer = document.getElementById("history-drawer");
    const drawerToggleBtn = document.getElementById("drawer-toggle-btn");
    const netStateDisplay = document.getElementById("net-state-display");
    const roleDisplay = document.getElementById("role-display");
    const acquireControlBtn = document.getElementById("acquire-control-btn");
    const logoutBtn = document.getElementById("logout-btn");
    const refreshProcessesBtn = document.getElementById("refresh-processes-btn");
    const attachPidSelect = document.getElementById("attach-pid-select");
    const attachProcessBtn = document.getElementById("attach-process-btn");
    const detachProcessBtn = document.getElementById("detach-process-btn");
    
    const fontIncBtn = document.getElementById("font-inc-btn");
    const fontDecBtn = document.getElementById("font-dec-btn");
    const fontSizeVal = document.getElementById("font-size-val");
    
    const systemDashboardBtn = document.getElementById("system-dashboard-btn");
    const closeDashboardBtn = document.getElementById("close-dashboard-btn");
    const dashboardOverlay = document.getElementById("dashboard-overlay");
    
    const confirmOverlay = document.getElementById("confirm-overlay");
    const confirmTitle = document.getElementById("confirm-title");
    const confirmMsg = document.getElementById("confirm-msg");
    const confirmCancel = document.getElementById("confirm-cancel");
    const confirmOk = document.getElementById("confirm-ok");
    
    // Set initial device name input value
    deviceNameInput.value = deviceName;
    deviceNameInput.addEventListener("change", () => {
        deviceName = deviceNameInput.value.trim() || "Mobile Browser";
        localStorage.setItem("phone_cmd_device_name", deviceName);
    });

    // ----------------------------------------------------
    // Initialize xterm.js
    // ----------------------------------------------------
    const term = new Terminal({
        cursorBlink: true,
        fontSize: termFontSize,
        scrollback: 3000,
        fontFamily: "Space Grotesk, monospace",
        theme: {
            background: "#000000",
            foreground: "#f3f4f6",
            cursor: "#a855f7",
            cursorAccent: "#000000",
            selectionBackground: "rgba(168, 85, 247, 0.3)"
        },
        allowProposedApi: true
    });
    
    const fitAddon = new FitAddon.FitAddon();
    term.loadAddon(fitAddon);
    term.open(document.getElementById("xterm-container"));
    
    // Handle Window Resize and Orientation Change
    window.addEventListener("resize", () => {
        fitAddon.fit();
        sendResize();
    });
    
    // Listen for direct terminal keyboard input
    term.onData(data => {
        if (terminalSocket && terminalSocket.readyState === WebSocket.OPEN && terminalRole === "controller") {
            terminalSocket.send(JSON.stringify({
                type: "terminal_input_text",
                data: { sessionId: "term-1", text: data }
            }));
        }
    });

    // Font size controls
    fontSizeVal.textContent = `${termFontSize}px`;
    fontIncBtn.addEventListener("click", () => {
        if (termFontSize < 20) {
            termFontSize += 1;
            term.options.fontSize = termFontSize;
            fontSizeVal.textContent = `${termFontSize}px`;
            localStorage.setItem("phone_cmd_font_size", termFontSize);
            fitAddon.fit();
            sendResize();
        }
    });
    fontDecBtn.addEventListener("click", () => {
        if (termFontSize > 9) {
            termFontSize -= 1;
            term.options.fontSize = termFontSize;
            fontSizeVal.textContent = `${termFontSize}px`;
            localStorage.setItem("phone_cmd_font_size", termFontSize);
            fitAddon.fit();
            sendResize();
        }
    });

    // Scroll bottom indicator
    term.onScroll(e => {
        const buffer = term.buffer.active;
        const totalLines = buffer.length;
        const viewPortLines = term.rows;
        const currentScroll = buffer.viewportY;
        
        if (totalLines - viewPortLines - currentScroll > 2) {
            scrollBottomBtn.classList.remove("hidden");
        } else {
            scrollBottomBtn.classList.add("hidden");
        }
    });
    scrollBottomBtn.addEventListener("click", () => {
        term.scrollToBottom();
        scrollBottomBtn.classList.add("hidden");
    });
    clearTermBtn.addEventListener("click", () => {
        term.clear();
    });

    // Auto-growing textarea
    commandInput.addEventListener("input", function() {
        this.style.height = "auto";
        this.style.height = (this.scrollHeight) + "px";
    });

    // ----------------------------------------------------
    // Pairing & Auth Flow
    // ----------------------------------------------------
    async function checkSession() {
        try {
            console.log("Checking session...");
            const res = await fetch("/api/status");
            console.log("Status check response:", res.status, res.statusText);
            if (res.ok) {
                const data = await res.json();
                console.log("Session data:", data);
                // Already authenticated, show console directly
                showScreen("console-screen");
                initWebSockets();
            } else {
                console.log("Not authenticated, showing pairing screen");
                showScreen("pairing-screen");
            }
        } catch (e) {
            console.error("Session check error:", e);
            showScreen("pairing-screen");
        }
    }
    
    // Trigger initial check
    checkSession();
    
    pairBtn.addEventListener("click", async () => {
        const code = pairingCodeInput.value.trim();
        if (!code) {
            showPairingError("请输入配对码。");
            return;
        }
        
        pairingError.textContent = "";
        pairBtn.disabled = true;
        pairBtn.innerHTML = '<i class="fa-solid fa-spinner fa-spin"></i> 正在连接...';
        
        try {
            const res = await fetch("/api/pair", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    code: code,
                    deviceId: deviceId,
                    deviceName: deviceName
                })
            });
            
            const result = await res.json();
            if (res.ok && result.success) {
                showScreen("console-screen");
                initWebSockets();
            } else {
                showPairingError(result.message || "配对失败，请重试。");
            }
        } catch (e) {
            showPairingError("网络连接错误，请检查Agent是否启动。");
        } finally {
            pairBtn.disabled = false;
            pairBtn.innerHTML = '<i class="fa-solid fa-link"></i> 立即配对连接';
        }
    });

    logoutBtn.addEventListener("click", () => {
        showConfirm("退出登录", "确定要注销此设备并断开连接吗？", async () => {
            try {
                await fetch("/api/logout", { method: "POST" });
            } catch (e) {}
            closeWebSockets();
            showScreen("pairing-screen");
        });
    });

    // Toggle Dashboard Overlay
    systemDashboardBtn.addEventListener("click", () => {
        dashboardOverlay.classList.remove("hidden");
    });

    closeDashboardBtn.addEventListener("click", () => {
        dashboardOverlay.classList.add("hidden");
    });

    dashboardOverlay.addEventListener("click", (e) => {
        if (e.target === dashboardOverlay) {
            dashboardOverlay.classList.add("hidden");
        }
    });

    // ----------------------------------------------------
    // WebSocket Communication
    // ----------------------------------------------------
    function initWebSockets() {
        closeWebSockets();
        
        const loc = window.location;
        const wsProtocol = loc.protocol === "https:" ? "wss:" : "ws:";
        const controlUrl = `${wsProtocol}//${loc.host}/ws/control`;
        const terminalUrl = `${wsProtocol}//${loc.host}/ws/terminal`;
        
        console.log("Initializing WebSockets:", { controlUrl, terminalUrl });
        netStateDisplay.textContent = "正在连接...";
        netStateDisplay.className = "state-indicator color-ram";
        
        // 1. Control WebSocket
        controlSocket = new WebSocket(controlUrl);
        controlSocket.onopen = () => {
            console.log("Control WebSocket connected");
            isConnected = true;
            netStateDisplay.textContent = "已连接";
            netStateDisplay.className = "state-indicator";
            // Start local ping interval to keep lock alive
            controlSocket.pingInterval = setInterval(() => {
                if (controlSocket.readyState === WebSocket.OPEN) {
                    controlSocket.send(JSON.stringify({ type: "ping" }));
                }
            }, 15000);
        };
        
        controlSocket.onerror = (event) => {
            console.error("Control WebSocket error:", event);
        };
        
        controlSocket.onmessage = (event) => {
            try {
                const msg = JSON.parse(event.data);
                handleControlMessage(msg);
            } catch (e) {
                console.error("Failed to parse control message", e);
            }
        };
        
        controlSocket.onclose = () => {
            console.log("Control WebSocket closed");
            clearInterval(controlSocket.pingInterval);
            handleClose();
        };

        // 2. Terminal WebSocket
        terminalSocket = new WebSocket(terminalUrl);
        // Force arraybuffer binary type for transport efficiency
        terminalSocket.binaryType = "arraybuffer";
        
        terminalSocket.onopen = () => {
            console.log("Terminal WebSocket connected");
            // Send terminal attach parameters once PTY dimensions are calculated
            fitAddon.fit();
            const cols = term.cols;
            const rows = term.rows;
            console.log("Terminal attach:", { cols, rows, lastOutputSequence: Number(lastOutputSequence) });
            terminalSocket.send(JSON.stringify({
                type: "terminal_attach",
                data: {
                    sessionId: "term-1",
                    lastOutputSequence: Number(lastOutputSequence),
                    cols: cols,
                    rows: rows,
                    requestControl: true
                }
            }));
        };
        
        terminalSocket.onerror = (event) => {
            console.error("Terminal WebSocket error:", event);
        };
        
        terminalSocket.onclose = () => {
            console.log("Terminal WebSocket closed");
        };
        
        terminalSocket.onmessage = (event) => {
            if (event.data instanceof ArrayBuffer) {
                handleBinaryTerminalFrame(event.data);
            } else {
                // JSON message
                try {
                    const msg = JSON.parse(event.data);
                    handleTerminalTextMessage(msg);
                } catch (e) {}
            }
        };
        
        terminalSocket.onclose = () => {
            handleClose();
        };
    }
    
    function closeWebSockets() {
        if (controlSocket) {
            controlSocket.close();
            controlSocket = null;
        }
        if (terminalSocket) {
            terminalSocket.close();
            terminalSocket = null;
        }
        isConnected = false;
    }
    
    function handleClose() {
        if (isConnected) {
            netStateDisplay.textContent = "连接断开，正在重连...";
            netStateDisplay.className = "state-indicator color-danger";
            isConnected = false;
            // Attempt reconnect in 3s
            setTimeout(() => {
                if (consoleScreen.classList.contains("active")) {
                    initWebSockets();
                }
            }, 3000);
        }
    }

    // ----------------------------------------------------
    // Message Handlers
    // ----------------------------------------------------
    function handleControlMessage(msg) {
        const type = msg.type;
        const data = msg.data || {};
        
        if (type === "hello") {
            terminalRole = data.role;
            updateRoleUI();
        } else if (type === "status_update") {
            // Update CPU/Memory
            if (data.system) {
                cpuVal.textContent = `${Math.round(data.system.cpuPercent)}%`;
                ramVal.textContent = `${Math.round(data.system.memoryPercent)}%`;
                
                // Uptime convert to readable
                const ut = data.system.systemUptimeSec;
                const d = Math.floor(ut / 86400);
                const h = Math.floor((ut % 86400) / 3600);
                const m = Math.floor((ut % 3600) / 60);
                uptimeVal.textContent = `${d}天 ${h}时 ${m}分`;
            }
            
            // Update Session details
            if (data.session) {
                pwdVal.textContent = data.session.workingDirectory;
                updateBadge(data.session.status);
                
                // Detect mode or targetPid change for hot redraw
                const newMode = data.session.mode;
                const newTargetPid = data.session.targetPid;
                if (newMode !== currentTerminalMode || newTargetPid !== currentTerminalTargetPid) {
                    currentTerminalMode = newMode;
                    currentTerminalTargetPid = newTargetPid;
                    
                    // Clear terminal UI & reset seq counter
                    term.clear();
                    lastOutputSequence = 0n;
                    
                    // Re-send terminal_attach to fetch fresh screen snapshot
                    if (terminalSocket && terminalSocket.readyState === WebSocket.OPEN) {
                        fitAddon.fit();
                        terminalSocket.send(JSON.stringify({
                            type: "terminal_attach",
                            data: {
                                sessionId: "term-1",
                                lastOutputSequence: 0,
                                cols: term.cols,
                                rows: term.rows,
                                requestControl: true
                            }
                        }));
                    }
                    
                    // Sync dropdown UI
                    updateSelectActiveOption(newTargetPid);
                }
                
                // Handle command timer
                if (data.session.status === "running" || data.session.status === "interrupting") {
                    activeCmdBanner.classList.remove("hidden");
                    activeCmdText.textContent = data.session.activeCommandText || "执行中...";
                    
                    if (data.session.activeCommandDurationMs > 0) {
                        startTimer(data.session.activeCommandDurationMs);
                    }
                    
                    // Switch run / stop buttons
                    runCmdBtn.classList.add("hidden");
                    interruptBtn.classList.remove("hidden");
                } else {
                    activeCmdBanner.classList.add("hidden");
                    stopTimer();
                    
                    runCmdBtn.classList.remove("hidden");
                    interruptBtn.classList.add("hidden");
                }
            }
            
            if (data.role) {
                terminalRole = data.role;
                updateRoleUI();
            }
        } else if (type === "command_started") {
            activeCmdBanner.classList.remove("hidden");
            activeCmdText.textContent = data.commandText || "执行中...";
            startTimer(0);
            runCmdBtn.classList.add("hidden");
            interruptBtn.classList.remove("hidden");
        } else if (type === "command_finished") {
            activeCmdBanner.classList.add("hidden");
            stopTimer();
            runCmdBtn.classList.remove("hidden");
            interruptBtn.classList.add("hidden");
            fetchHistory();
        } else if (type === "control_response") {
            if (data.success) {
                terminalRole = data.role;
                updateRoleUI();
            }
        }
    }
    
    function handleTerminalTextMessage(msg) {
        if (msg.type === "terminal_attached") {
            terminalRole = msg.data.role;
            updateRoleUI();
            pwdVal.textContent = msg.data.workingDirectory;
            updateBadge(msg.data.status);
            fetchHistory();
        } else if (msg.type === "terminal_reset") {
            term.clear();
            lastOutputSequence = 0n;
        } else if (msg.type === "terminal_resync_required") {
            // Re-attach to pull latest snapshot
            sendResize();
        }
    }
    
    function handleBinaryTerminalFrame(buffer) {
        // Parse 20 bytes magic header
        const view = new DataView(buffer);
        
        // Verify Magic TRM1
        const magic = String.fromCharCode(view.getUint8(0), view.getUint8(1), view.getUint8(2), view.getUint8(3));
        if (magic !== "TRM1") {
            console.error("Invalid binary frame magic");
            return;
        }
        
        const version = view.getUint8(4);
        const flags = view.getUint8(5);
        const headerLen = view.getUint16(6, false); // big endian
        
        // BigInt sequence
        const seqHigh = view.getUint32(8, false);
        const seqLow = view.getUint32(12, false);
        const seq = (BigInt(seqHigh) << 32n) + BigInt(seqLow);
        
        const payloadLen = view.getUint32(16, false);
        
        // Extract payload bytes
        const payloadBytes = new Uint8Array(buffer, headerLen, payloadLen);
        
        // Write to terminal
        const text = new TextDecoder().decode(payloadBytes);
        term.write(text);
        term.scrollToBottom();
        
        // Update sequence
        const nextSeq = seq + BigInt(payloadLen);
        if (nextSeq > lastOutputSequence) {
            lastOutputSequence = nextSeq;
        }
        
        // Send ACK
        if (terminalSocket && terminalSocket.readyState === WebSocket.OPEN) {
            terminalSocket.send(JSON.stringify({
                type: "terminal_ack",
                data: {
                    sessionId: "term-1",
                    outputSequence: Number(lastOutputSequence)
                }
            }));
        }
    }

    // Send current cols and rows to PTY
    function sendResize() {
        if (terminalSocket && terminalSocket.readyState === WebSocket.OPEN) {
            terminalSocket.send(JSON.stringify({
                type: "terminal_resize",
                data: {
                    sessionId: "term-1",
                    cols: term.cols,
                    rows: term.rows
                }
            }));
        }
    }

    // ----------------------------------------------------
    // User Action Triggers
    // ----------------------------------------------------
    runCmdBtn.addEventListener("click", submitCommand);
    commandInput.addEventListener("keydown", (e) => {
        // Enter runs the command, Shift+Enter adds newline
        if (e.key === "Enter" && !e.shiftKey) {
            e.preventDefault();
            submitCommand();
        }
    });
    
    // Refit terminal layout when mobile virtual keyboard is shown/hidden
    commandInput.addEventListener("focus", () => {
        setTimeout(() => {
            fitAddon.fit();
            sendResize();
        }, 300);
    });
    commandInput.addEventListener("blur", () => {
        setTimeout(() => {
            fitAddon.fit();
            sendResize();
        }, 100);
    });
    
    function submitCommand() {
        const cmd = commandInput.value.trim();
        if (!cmd) return;
        
        if (controlSocket && controlSocket.readyState === WebSocket.OPEN) {
            controlSocket.send(JSON.stringify({
                type: "command_submit",
                data: {
                    sessionId: "term-1",
                    command: cmd
                }
            }));
            
            // Clear input box and reset height
            commandInput.value = "";
            commandInput.style.height = "38px";
        }
    }

    interruptBtn.addEventListener("click", () => {
        if (terminalSocket && terminalSocket.readyState === WebSocket.OPEN) {
            // First interrupt sends Ctrl+C
            terminalSocket.send(JSON.stringify({
                type: "terminal_signal",
                data: { sessionId: "term-1", signal: "ctrl_c" }
            }));
        }
    });

    // Acquire lock role
    acquireControlBtn.addEventListener("click", () => {
        if (controlSocket && controlSocket.readyState === WebSocket.OPEN) {
            controlSocket.send(JSON.stringify({
                type: "request_control"
            }));
        }
    });

    // Quick keys event listener
    document.querySelectorAll(".key-btn").forEach(btn => {
        btn.addEventListener("click", () => {
            const key = btn.getAttribute("data-key");
            const sig = btn.getAttribute("data-signal");
            const rawText = btn.getAttribute("data-raw-text");
            
            if (terminalSocket && terminalSocket.readyState === WebSocket.OPEN) {
                if (key) {
                    terminalSocket.send(JSON.stringify({
                        type: "terminal_key",
                        data: { sessionId: "term-1", key: key, modifiers: [] }
                    }));
                } else if (sig) {
                    terminalSocket.send(JSON.stringify({
                        type: "terminal_signal",
                        data: { sessionId: "term-1", signal: sig }
                    }));
                } else if (rawText) {
                    if (terminalRole === "controller") {
                        terminalSocket.send(JSON.stringify({
                            type: "terminal_input_text",
                            data: { sessionId: "term-1", text: rawText }
                        }));
                    }
                }
            }
        });
    });

    // Handle clicking terminal container to focus xterm and pull up mobile keyboard
    const xtermContainer = document.getElementById("xterm-container");
    if (xtermContainer) {
        xtermContainer.addEventListener("click", () => {
            term.focus();
        });
    }

    // Drawer toggle
    if (drawerToggleBtn && historyDrawer) {
        const drawerStateKey = "phone_cmd_history_drawer_collapsed";

        function setDrawerCollapsed(collapsed) {
            if (collapsed) {
                historyDrawer.classList.add("collapsed");
                drawerToggleBtn.querySelector("i").classList.add("fa-chevron-up");
                drawerToggleBtn.querySelector("i").classList.remove("fa-chevron-down");
            } else {
                historyDrawer.classList.remove("collapsed");
                drawerToggleBtn.querySelector("i").classList.add("fa-chevron-down");
                drawerToggleBtn.querySelector("i").classList.remove("fa-chevron-up");
            }
            localStorage.setItem(drawerStateKey, collapsed ? "1" : "0");
        }

        drawerToggleBtn.addEventListener("click", () => {
            setDrawerCollapsed(!historyDrawer.classList.contains("collapsed"));
        });

        const saved = localStorage.getItem(drawerStateKey);
        setDrawerCollapsed(saved === "1");
    }

    // Drawer System Action Cards
    document.querySelectorAll(".action-card").forEach(card => {
        card.addEventListener("click", () => {
            const action = card.getAttribute("data-action");
            if (action === "lock") {
                triggerSystemAction("lock");
            } else if (action === "taskmgr") {
                triggerSystemAction("taskmgr");
            } else if (action === "restart_cmd") {
                showConfirm("重启 CMD 会话", "这会强制终止当前正在运行的命令并重新开启终端，是否继续？", () => {
                    if (terminalSocket && terminalSocket.readyState === WebSocket.OPEN) {
                        terminalSocket.send(JSON.stringify({
                            type: "terminal_restart"
                        }));
                    }
                });
            } else if (action === "shutdown") {
                showConfirm("延迟关机", "警告：将在60秒后关闭计算机，确定要关机吗？", () => {
                    triggerSystemAction("shutdown");
                });
            }
        });
    });
    
    async function triggerSystemAction(actionId) {
        try {
            const res = await fetch("/api/action", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ action: actionId })
            });
            const data = await res.json();
            if (!res.ok) {
                alert(data.message || "操作执行失败。");
            }
        } catch (e) {
            alert("网络请求失败，请重试。");
        }
    }

    // ----------------------------------------------------
    // Command History
    // ----------------------------------------------------
    async function fetchHistory() {
        try {
            const res = await fetch("/api/history");
            const result = await res.json();
            if (res.ok && result.success) {
                renderHistory(result.data);
            }
        } catch (e) {}
    }
    
    function renderHistory(items) {
        if (!items || items.length === 0) {
            historyList.innerHTML = '<p class="empty-state-text">暂无执行历史</p>';
            return;
        }
        
        // Show reverse chronological
        const sorted = [...items].reverse();
        historyList.innerHTML = sorted.map(item => {
            const duration = item.durationMs > 0 ? (item.durationMs / 1000).toFixed(1) + "s" : "";
            const statusClass = item.status === "succeeded" ? "color-cpu" : item.status === "failed" ? "color-danger" : "color-time";
            const statusText = item.status === "succeeded" ? "成功" : item.status === "failed" ? `失败(${item.exitCode})` : "运行中";
            
            return `
                <div class="history-item" data-cmd="${escapeHTML(item.commandText)}">
                    <div class="history-item-top">
                        <span><i class="fa-solid fa-code"></i> ${statusText}</span>
                        <span>${duration}</span>
                    </div>
                    <div class="history-cmd-text">${escapeHTML(item.commandText)}</div>
                </div>
            `;
        }).join("");
        
        // Add click events to items to load them into the command line
        document.querySelectorAll(".history-item").forEach(el => {
            el.addEventListener("click", () => {
                const cmd = el.getAttribute("data-cmd");
                commandInput.value = cmd;
                commandInput.focus();
                // Trigger auto height adjust
                commandInput.dispatchEvent(new Event("input"));
            });
        });
    }

    // ----------------------------------------------------
    // UI Utility Helpers
    // ----------------------------------------------------
    function showScreen(screenId) {
        document.querySelectorAll(".screen").forEach(s => s.classList.remove("active"));
        document.getElementById(screenId).classList.add("active");
        if (screenId === "console-screen") {
            fetchConsoleProcesses();
            setTimeout(() => {
                fitAddon.fit();
                sendResize();
            }, 100);
        }
    }

    function showPairingError(msg) {
        pairingError.textContent = msg;
    }

    function updateRoleUI() {
        if (terminalRole === "controller") {
            roleBadge.textContent = "控制权";
            roleBadge.className = "role-badge badge-running";
            roleDisplay.textContent = "主控制设备";
            acquireControlBtn.classList.add("hidden");
        } else {
            roleBadge.textContent = "旁观中";
            roleBadge.className = "role-badge";
            roleDisplay.textContent = "只读查看角色";
            acquireControlBtn.classList.remove("hidden");
        }
    }

    function updateBadge(status) {
        shellStateBadge.textContent = getStatusText(status);
        shellStateBadge.className = `badge badge-${status}`;
    }

    function getStatusText(status) {
        const mapping = {
            "starting": "启动中",
            "idle": "空闲",
            "running": "正在执行",
            "interactive": "交互模式",
            "interrupting": "正在中断",
            "exited": "已退出",
            "error": "发生错误",
            "restarting": "重启中"
        };
        return mapping[status] || status;
    }

    function startTimer(initialMs) {
        stopTimer();
        commandTimer.classList.remove("hidden");
        
        activeCommandStart = Date.now() - initialMs;
        
        function tick() {
            const diff = Date.now() - activeCommandStart;
            const sec = Math.floor(diff / 1000) % 60;
            const min = Math.floor(diff / 60000);
            timerVal.textContent = `${min.toString().padStart(2, '0')}:${sec.toString().padStart(2, '0')}`;
        }
        
        tick();
        activeCommandTimer = setInterval(tick, 1000);
    }
    
    function stopTimer() {
        if (activeCommandTimer) {
            clearInterval(activeCommandTimer);
            activeCommandTimer = null;
        }
        commandTimer.classList.add("hidden");
    }



    // Custom confirm overlays
    let confirmCallback = null;
    function showConfirm(title, msg, callback) {
        confirmTitle.textContent = title;
        confirmMsg.textContent = msg;
        confirmOverlay.classList.remove("hidden");
        confirmCallback = callback;
    }
    
    confirmCancel.addEventListener("click", () => {
        confirmOverlay.classList.add("hidden");
        confirmCallback = null;
    });
    
    confirmOk.addEventListener("click", () => {
        confirmOverlay.classList.add("hidden");
        if (confirmCallback) {
            confirmCallback();
            confirmCallback = null;
        }
    });

    function escapeHTML(str) {
        return str.replace(/[&<>'"]/g, 
            tag => ({
                '&': '&amp;',
                '<': '&lt;',
                '>': '&gt;',
                "'": '&#39;',
                '"': '&quot;'
            }[tag] || tag)
        );
    }

    // ----------------------------------------------------
    // Process Takeover API Handlers & UI bindings
    // ----------------------------------------------------
    async function fetchConsoleProcesses() {
        const icon = refreshProcessesBtn.querySelector("i");
        if (icon) icon.classList.add("fa-spin");
        refreshProcessesBtn.disabled = true;

        try {
            const res = await fetch("/api/processes");
            const result = await res.json();
            if (res.ok && result.success) {
                renderProcessOptions(result.data);
            }
        } catch (e) {
            console.error("Failed to fetch processes:", e);
        } finally {
            if (icon) icon.classList.remove("fa-spin");
            refreshProcessesBtn.disabled = false;
        }
    }

    function renderProcessOptions(processes) {
        let html = '<option value="">-- 选择运行中的窗口 --</option>';
        if (processes && processes.length > 0) {
            processes.forEach(p => {
                const isCurrent = p.pid === currentTerminalTargetPid;
                html += `<option value="${p.pid}" ${isCurrent ? "selected" : ""}>[${p.pid}] ${escapeHTML(p.title)}</option>`;
            });
        } else {
            html = '<option value="">-- 未发现活动控制台 --</option>';
        }
        attachPidSelect.innerHTML = html;
    }

    function updateSelectActiveOption(pid) {
        if (pid === null || pid === undefined) {
            attachPidSelect.value = "";
        } else {
            attachPidSelect.value = pid.toString();
        }
    }

    refreshProcessesBtn.addEventListener("click", (e) => {
        e.preventDefault();
        fetchConsoleProcesses();
    });

    attachProcessBtn.addEventListener("click", async () => {
        const pid = attachPidSelect.value;
        if (!pid) {
            alert("请先选择一个待接管的控制台进程！");
            return;
        }

        attachProcessBtn.disabled = true;
        try {
            const res = await fetch("/api/attach", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ pid: parseInt(pid) })
            });
            const result = await res.json();
            if (res.ok && result.success) {
                // Success - the WebSocket state push will trigger term.clear and redraw
                console.log(result.message);
            } else {
                alert(result.message || "接管失败，可能无权限或者进程已关闭。");
            }
        } catch (e) {
            alert("网络请求失败，请检查 Agent 服务状态。");
        } finally {
            attachProcessBtn.disabled = false;
        }
    });

    detachProcessBtn.addEventListener("click", () => {
        showConfirm("恢复默认终端", "确定要断开当前的外部接管，并恢复至内置默认 CMD 命令行吗？", async () => {
            detachProcessBtn.disabled = true;
            try {
                const res = await fetch("/api/detach", { method: "POST" });
                const result = await res.json();
                if (res.ok && result.success) {
                    console.log(result.message);
                } else {
                    alert(result.message || "断开失败。");
                }
            } catch (e) {
                alert("网络请求失败，请重试。");
            } finally {
                detachProcessBtn.disabled = false;
            }
        });
    });
});
