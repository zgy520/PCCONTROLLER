from typing import List, Optional
from phone_cmd_control.logging_setup import logger

# Map JavaScript key names to ANSI escape sequences
KEY_MAP = {
    "ArrowUp": "\x1b[A",
    "ArrowDown": "\x1b[B",
    "ArrowRight": "\x1b[C",
    "ArrowLeft": "\x1b[D",
    "Backspace": "\x08",       # Backspace character for CMD
    "Tab": "\t",
    "Escape": "\x1b",
    "Enter": "\r",            # CMD expects carriage return \r
    "Delete": "\x1b[3~",
    "Home": "\x1b[H",
    "End": "\x1b[F",
    "PageUp": "\x1b[5~",
    "PageDown": "\x1b[6~",
    "F1": "\x1bOP",
    "F2": "\x1bOQ",
    "F3": "\x1bOR",
    "F4": "\x1bOS",
    "F5": "\x1b[15~",
    "F6": "\x1b[17~",
    "F7": "\x1b[18~",
    "F8": "\x1b[19~",
    "F9": "\x1b[20~",
    "F10": "\x1b[21~",
    "F11": "\x1b[23~",
    "F12": "\x1b[24~",
}

# Control characters (Ctrl + Key)
CTRL_MAP = {
    "a": "\x01", "b": "\x02", "c": "\x03", "d": "\x04", "e": "\x05", "f": "\x06",
    "g": "\x07", "h": "\x08", "i": "\x09", "j": "\x0a", "k": "\x0b", "l": "\x0c",
    "m": "\x0d", "n": "\x0e", "o": "\x0f", "p": "\x10", "q": "\x11", "r": "\x12",
    "s": "\x13", "t": "\x14", "u": "\x15", "v": "\x16", "w": "\x17", "x": "\x18",
    "y": "\x19", "z": "\x1a",
}

def translate_key(key: str, modifiers: Optional[List[str]] = None) -> Optional[bytes]:
    """
    Translates a key name and optional modifiers into its ANSI byte sequence.
    """
    modifiers = modifiers or []
    is_ctrl = "ctrl" in modifiers or "control" in modifiers
    
    if is_ctrl:
        key_lower = key.lower()
        if key_lower in CTRL_MAP:
            return CTRL_MAP[key_lower].encode("utf-8")
        else:
            logger.debug(f"Unhandled Ctrl combination: Ctrl+{key}")
            return None

    # Handle standard key mapping
    if key in KEY_MAP:
        return KEY_MAP[key].encode("utf-8")
        
    # If it's a single character and no ctrl, just return it directly
    if len(key) == 1:
        return key.encode("utf-8")
        
    logger.warning(f"Unknown key input received: {key} (modifiers: {modifiers})")
    return None
