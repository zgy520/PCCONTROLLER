import os
import yaml
from pydantic import BaseModel, Field
from typing import List, Optional

class AppSettings(BaseModel):
    name: str = "Phone CMD Control"
    log_level: str = "INFO"
    data_dir: str = Field(default="%LOCALAPPDATA%/PhoneCmdControl")

class NetworkSettings(BaseModel):
    mode: str = "lan"  # lan | tailscale
    host: str = "0.0.0.0"
    port: int = 8765
    allowed_origins: List[str] = Field(default_factory=list)

class TerminalSettings(BaseModel):
    shell: str = "cmd.exe"
    shell_args: List[str] = Field(default_factory=lambda: ["/D", "/Q", "/K"])
    initial_directory: str = Field(default="%USERPROFILE%")
    utf8_code_page: bool = True
    cols: int = 80
    rows: int = 30
    max_sessions: int = 1
    idle_retention_minutes: int = 30
    output_buffer_bytes: int = 5242880  # 5MB
    output_retention_minutes: int = 30
    max_unacked_bytes_per_client: int = 1048576  # 1MB
    ctrl_c_timeout_seconds: int = 5
    command_max_bytes: int = 16384
    command_history_limit: int = 100

class ControlSettings(BaseModel):
    single_controller: bool = True
    controller_release_seconds: int = 30
    viewer_enabled: bool = True

class AuthSettings(BaseModel):
    pairing_code_ttl_seconds: int = 120
    session_ttl_seconds: int = 7200
    max_pair_attempts_per_minute: int = 5

class MonitoringSettings(BaseModel):
    interval_seconds: int = 3

class LoggingSettings(BaseModel):
    retention_days: int = 14
    audit_actions: bool = True
    store_command_text: bool = True
    persist_terminal_output: bool = False
    console: bool = False

class Config(BaseModel):
    app: AppSettings = Field(default_factory=AppSettings)
    network: NetworkSettings = Field(default_factory=NetworkSettings)
    terminal: TerminalSettings = Field(default_factory=TerminalSettings)
    control: ControlSettings = Field(default_factory=ControlSettings)
    auth: AuthSettings = Field(default_factory=AuthSettings)
    monitoring: MonitoringSettings = Field(default_factory=MonitoringSettings)
    logging: LoggingSettings = Field(default_factory=LoggingSettings)

def load_config(config_path: str = "config.yaml") -> Config:
    if not os.path.exists(config_path):
        return Config()
    
    with open(config_path, "r", encoding="utf-8") as f:
        try:
            data = yaml.safe_load(f) or {}
            return Config(**data)
        except Exception as e:
            print(f"Warning: Failed to parse config file: {e}. Using defaults.")
            return Config()

# Global config instance
config: Config = load_config()

def get_resolved_data_dir() -> str:
    return os.path.abspath(os.path.expandvars(config.app.data_dir))
