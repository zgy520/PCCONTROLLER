PYTHON = .venv/Scripts/python.exe
APP_NAME = phone_cmd_control

.PHONY: help run kill ps

help:
	@echo "Available commands:"
	@echo "  make run       - Start the application"
	@echo "  make kill      - Stop any running instances of the application"
	@echo "  make kill PID=n - Stop a specific process by PID"
	@echo "  make ps        - List running instances of the application"

run:
	@$(PYTHON) -m $(APP_NAME)

kill:
	@powershell -NoProfile -Command "\
		$$p = '$(PID)'; \
		if ($$p -match '^[0-9]+$$') { \
			Stop-Process -Id $$p -Force -ErrorAction SilentlyContinue; \
			Write-Host \"Killed PID $$p\"; \
		} else { \
			$$found = $$false; \
			Get-WmiObject Win32_Process | Where-Object { $$_.Name -eq 'python.exe' -and $$_.CommandLine -like '*$(APP_NAME)*' } | ForEach-Object { \
				try { \
					Stop-Process -Id $$_.ProcessId -Force -ErrorAction Stop; \
					Write-Host ('Killed process ' + $$_.ProcessId + ': ' + $$_.CommandLine); \
					$$found = $$true; \
				} catch { \
					Write-Warning ('Failed to kill process ' + $$_.ProcessId + ': ' + $$_.Exception.Message); \
				} \
			}; \
			if (-not $$found) { Write-Host 'No $(APP_NAME) processes found.' } \
		}"

ps:
	@powershell -NoProfile -Command "Write-Host '--- Python Application Processes ---' -ForegroundColor Cyan"
	@powershell -NoProfile -Command "Get-WmiObject Win32_Process | Where-Object { $$_.Name -eq 'python.exe' -and $$_.CommandLine -like '*$(APP_NAME)*' } | Select-Object ProcessId, CommandLine | Format-Table -AutoSize"
	@powershell -NoProfile -Command "Write-Host '--- Detectable Console Windows (including Cascadia) ---' -ForegroundColor Cyan"
	@$(PYTHON) tests/dump_console_processes.py
