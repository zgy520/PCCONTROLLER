import asyncio
import json
import struct
import time
from aiohttp import web
from phone_cmd_control.terminal.manager import session_manager_instance
from phone_cmd_control.terminal.key_mapping import translate_key
from phone_cmd_control.logging_setup import logger
from phone_cmd_control.security.origin import validate_origin
from phone_cmd_control.config import config

# Active terminal websocket connections: ws -> {device_id, session_id, last_ack_seq}
active_terminal_websockets = {}

def make_binary_frame(sequence: int, payload: bytes) -> bytes:
    """
    Constructs a 20-byte magic header binary frame for terminal data transport.
    Format: Magic (4s: TRM1), Version (B: 1), Flags (B: 0), HeaderLen (H: 20), Sequence (Q: uint64), Length (I: uint32) + Payload
    """
    header = struct.pack(">4s B B H Q I", b"TRM1", 1, 0, 20, sequence, len(payload))
    return header + payload

async def ws_terminal_handler(request: web.Request) -> web.WebSocketResponse:
    # Validate Origin
    origin = request.headers.get("Origin")
    if not validate_origin(origin):
        return web.Response(text="Origin rejected", status=403)

    device_id = request["device_id"]
    ws = web.WebSocketResponse(heartbeat=10.0)
    await ws.prepare(request)

    logger.info(f"New terminal WebSocket connection established from device {device_id} (IP: {request.remote})")
    
    # Store WS context
    active_terminal_websockets[ws] = {
        "device_id": device_id,
        "session_id": None,
        "last_ack_seq": 0
    }

    try:
        async for msg in ws:
            if msg.type == web.WSMsgType.TEXT:
                try:
                    payload = json.loads(msg.data)
                except Exception:
                    continue
                
                msg_type = payload.get("type")
                msg_data = payload.get("data", {})
                req_id = payload.get("requestId")
                
                session = session_manager_instance.get_or_create_session()
                
                if msg_type == "terminal_attach":
                    session_id = msg_data.get("sessionId", "term-1")
                    last_seq = msg_data.get("lastOutputSequence", 0)
                    cols = msg_data.get("cols", config.terminal.cols)
                    rows = msg_data.get("rows", config.terminal.rows)
                    request_control = msg_data.get("requestControl", False)
                    
                    # Update active PTY size
                    session.resize(cols, rows)
                    
                    # Try to acquire control if requested
                    if request_control:
                        session_manager_instance.request_control(device_id)
                        
                    # Update client context
                    active_terminal_websockets[ws]["session_id"] = session_id
                    
                    role = session_manager_instance.get_role(device_id)
                    logger.info(f"Device {device_id} attached to session {session_id} as {role} (last_seq={last_seq})")
                    
                    # Confirm attachment
                    await ws.send_json({
                        "type": "terminal_attached",
                        "requestId": req_id,
                        "data": {
                            "sessionId": session.session_id,
                            "role": role,
                            "status": session.status,
                            "shellPid": session.shell_pid,
                            "currentOutputSequence": session.output_buffer.current_sequence,
                            "activeCommandId": session.active_command_id,
                            "workingDirectory": session.working_directory
                        }
                    })
                    
                    # Catch-up output from buffer
                    recovered_bytes = session.output_buffer.get_data_since(last_seq)
                    if recovered_bytes is None:
                        # Evicted - send reset and full snapshot
                        logger.info(f"Reconnection seq {last_seq} evicted. Resetting terminal client.")
                        await ws.send_json({
                            "type": "terminal_reset",
                            "data": {
                                "message": "输出缓存过期，已重置终端显示。"
                            }
                        })
                        start_seq, snapshot_data = session.output_buffer.get_snapshot()
                        if snapshot_data:
                            # Send snapshot as binary
                            await ws.send_bytes(make_binary_frame(start_seq, snapshot_data))
                    else:
                        # Send missing bytes
                        if recovered_bytes:
                            await ws.send_bytes(make_binary_frame(last_seq, recovered_bytes))
                            
                elif msg_type == "terminal_input_text":
                    # Check permissions: only active controller can write
                    role = session_manager_instance.get_role(device_id)
                    if role != "controller":
                        await ws.send_json({
                            "type": "error",
                            "data": {"code": "TERMINAL_NOT_CONTROLLER", "message": "只有当前控制者有终端输入权限。"}
                        })
                        continue
                        
                    text = msg_data.get("text", "")
                    if text:
                        if len(text.encode("utf-8")) > 8192:
                            await ws.send_json({
                                "type": "error",
                                "data": {"code": "INVALID_MESSAGE", "message": "单次文本输入超出限制。"}
                            })
                            continue
                        session.write_raw(text)
                        session_manager_instance.keep_alive(device_id)
                        
                elif msg_type == "terminal_key":
                    role = session_manager_instance.get_role(device_id)
                    if role != "controller":
                        continue
                        
                    key = msg_data.get("key")
                    modifiers = msg_data.get("modifiers", [])
                    if key:
                        seq_bytes = translate_key(key, modifiers)
                        if seq_bytes:
                            session.write_raw(seq_bytes.decode("utf-8", errors="ignore"))
                            session_manager_instance.keep_alive(device_id)
                            
                elif msg_type == "terminal_resize":
                    cols = msg_data.get("cols")
                    rows = msg_data.get("rows")
                    if cols and rows:
                        session.resize(cols, rows)
                        
                elif msg_type == "terminal_signal":
                    role = session_manager_instance.get_role(device_id)
                    if role != "controller":
                        continue
                    signal = msg_data.get("signal")
                    if signal:
                        session.send_signal(signal)
                        
                elif msg_type == "terminal_restart":
                    role = session_manager_instance.get_role(device_id)
                    if role != "controller":
                        continue
                    # Force session restart
                    session.restart()
                    
                elif msg_type == "terminal_ack":
                    seq = msg_data.get("outputSequence", 0)
                    active_terminal_websockets[ws]["last_ack_seq"] = seq
                    session_manager_instance.keep_alive(device_id)
                    
            elif msg.type == web.WSMsgType.ERROR:
                logger.error(f"Terminal WebSocket connection error: {ws.exception()}")
    except asyncio.CancelledError:
        logger.info(f"Terminal WebSocket handler canceled for device {device_id}")
    except Exception as e:
        logger.exception(f"Unexpected terminal websocket exception for {device_id}: {e}")
    finally:
        active_terminal_websockets.pop(ws, None)
        if not ws.closed:
            await ws.close(code=1001, message=b"Server shutdown")
        logger.info(f"Terminal WebSocket connection closed for device {device_id}")
    return ws

def broadcast_terminal_output(session, data: bytes):
    """
    Broadcasts raw terminal data to all attached WebSocket connections as a binary frame.
    Calculates sequence number dynamically based on the session's buffer state.
    """
    if not active_terminal_websockets or not data:
        return
        
    # Calculate start sequence of this data chunk
    seq = session.output_buffer.current_sequence - len(data)
    frame = make_binary_frame(seq, data)
    
    # Broadcast to all WebSockets attached to this session
    for ws, info in active_terminal_websockets.items():
        if not ws.closed and info["session_id"] == session.session_id:
            # Check backpressure: if a client falls behind too much (unacked bytes > threshold),
            # we can skip sending and require them to resync later.
            # config.terminal.max_unacked_bytes_per_client default 1MB
            unacked = seq - info["last_ack_seq"]
            if unacked > config.terminal.max_unacked_bytes_per_client:
                # Require resync
                logger.warning(f"Client {info['device_id']} fell behind by {unacked} bytes. Forcing resync.")
                asyncio.create_task(ws.send_json({
                    "type": "terminal_resync_required",
                    "data": {"message": "网络延迟过高，正在重新同步终端显示。"}
                }))
                info["session_id"] = None # Detach temporarily to stop streaming
                continue
                
            asyncio.create_task(ws.send_bytes(frame))

# Setup session hooks for real-time output broadcast
def register_terminal_broadcasts(session):
    # Register the output callback
    def on_output(data_bytes):
        broadcast_terminal_output(session, data_bytes)
        
    session.register_callbacks(
        on_output=on_output,
        on_status=lambda summary: None # handled by control ws
    )
