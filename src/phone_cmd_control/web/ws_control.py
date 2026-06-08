import asyncio
import json
import time
from aiohttp import web
from phone_cmd_control.terminal.manager import session_manager_instance
from phone_cmd_control.monitoring.system_stats import get_system_stats
from phone_cmd_control.logging_setup import logger
from phone_cmd_control.config import config
from phone_cmd_control.security.origin import validate_origin

# Active control websocket connections
active_control_websockets = set()

async def ws_control_handler(request: web.Request) -> web.WebSocketResponse:
    # Validate Origin
    origin = request.headers.get("Origin")
    if not validate_origin(origin):
        return web.Response(text="Origin rejected", status=403)
        
    device_id = request["device_id"]
    ws = web.WebSocketResponse(heartbeat=10.0)
    await ws.prepare(request)
    
    active_control_websockets.add(ws)
    logger.info(f"New control WebSocket connection established from device {device_id} (IP: {request.remote})")
    
    # Send Hello message
    role = session_manager_instance.get_role(device_id)
    await ws.send_json({
        "type": "hello",
        "timestamp": int(time.time() * 1000),
        "data": {
            "version": "1.0.0",
            "deviceId": device_id,
            "role": role
        }
    })
    
    # Send initial status
    await ws.send_json({
        "type": "status_update",
        "timestamp": int(time.time() * 1000),
        "data": {
            "system": get_system_stats(),
            "session": session_manager_instance.get_or_create_session().get_summary(),
            "role": role
        }
    })

    # Task to periodically push status updates to this socket
    async def status_pusher():
        try:
            while not ws.closed:
                await asyncio.sleep(config.monitoring.interval_seconds)
                role = session_manager_instance.get_role(device_id)
                session = session_manager_instance.get_or_create_session()
                await ws.send_json({
                    "type": "status_update",
                    "timestamp": int(time.time() * 1000),
                    "data": {
                        "system": get_system_stats(),
                        "session": session.get_summary(),
                        "role": role
                    }
                })
        except asyncio.CancelledError:
            pass
        except Exception as e:
            logger.error(f"Error in status pusher task: {e}")

    pusher_task = asyncio.create_task(status_pusher())

    try:
        async for msg in ws:
            if msg.type == web.WSMsgType.TEXT:
                try:
                    payload = json.loads(msg.data)
                except Exception:
                    await ws.send_json({
                        "type": "error",
                        "data": {"code": "INVALID_MESSAGE", "message": "消息格式错误（非有效JSON）。"}
                    })
                    continue
                
                msg_type = payload.get("type")
                req_id = payload.get("requestId")
                
                if msg_type == "request_control":
                    success = session_manager_instance.request_control(device_id)
                    role = session_manager_instance.get_role(device_id)
                    await ws.send_json({
                        "type": "control_response",
                        "requestId": req_id,
                        "data": {"success": success, "role": role}
                    })
                    # Broadcast status update immediately on change
                    await broadcast_status()
                    
                elif msg_type == "release_control":
                    session_manager_instance.release_control(device_id)
                    await ws.send_json({
                        "type": "control_response",
                        "requestId": req_id,
                        "data": {"success": True, "role": "viewer"}
                    })
                    await broadcast_status()
                    
                elif msg_type == "command_submit":
                    cmd_data = payload.get("data", {})
                    command = cmd_data.get("command")
                    if not command:
                        await ws.send_json({
                            "type": "error",
                            "requestId": req_id,
                            "data": {"code": "INVALID_MESSAGE", "message": "命令内容不能为空。"}
                        })
                        continue
                        
                    if len(command.encode("utf-8")) > config.terminal.command_max_bytes:
                        await ws.send_json({
                            "type": "error",
                            "requestId": req_id,
                            "data": {"code": "COMMAND_TOO_LARGE", "message": "命令长度超出限制。"}
                        })
                        continue
                        
                    try:
                        history_item = session_manager_instance.submit_command(device_id, command)
                        await ws.send_json({
                            "type": "command_submitted",
                            "requestId": req_id,
                            "data": {"commandId": history_item["commandId"]}
                        })
                        await broadcast_status()
                    except PermissionError:
                        await ws.send_json({
                            "type": "error",
                            "requestId": req_id,
                            "data": {"code": "TERMINAL_NOT_CONTROLLER", "message": "只有当前控制者才能执行命令。"}
                        })
                    except RuntimeError as e:
                        await ws.send_json({
                            "type": "error",
                            "requestId": req_id,
                            "data": {"code": "COMMAND_ALREADY_RUNNING", "message": str(e)}
                        })
                elif msg_type == "ping":
                    # Keep controller lock alive on ping
                    session_manager_instance.keep_alive(device_id)
                    await ws.send_json({"type": "pong", "requestId": req_id})
            elif msg.type == web.WSMsgType.ERROR:
                logger.error(f"WebSocket connection closed with error: {ws.exception()}")
    except asyncio.CancelledError:
        logger.info(f"Control WebSocket handler canceled for device {device_id}")
    except Exception as e:
        logger.exception(f"Unexpected control websocket exception for {device_id}: {e}")
    finally:
        pusher_task.cancel()
        active_control_websockets.discard(ws)
        # Release control if the controller disconnects (this is also timed out automatically in the manager)
        session_manager_instance.check_controller_timeout()
        if not ws.closed:
            await ws.close(code=1001, message=b"Server shutdown")
        logger.info(f"Control WebSocket connection closed for device {device_id}")
    return ws

async def broadcast_message(msg_dict: dict):
    """
    Broadcasts a message to all connected control WebSockets.
    """
    if not active_control_websockets:
        return
        
    tasks = []
    # Dump to JSON once
    payload = json.dumps(msg_dict)
    for ws in active_control_websockets:
        if not ws.closed:
            tasks.append(ws.send_str(payload))
            
    if tasks:
        await asyncio.gather(*tasks, return_exceptions=True)

async def broadcast_status():
    """
    Helper to broadcast status update immediately to all clients.
    """
    # Force timeout check
    session_manager_instance.check_controller_timeout()
    
    stats = get_system_stats()
    session = session_manager_instance.get_or_create_session()
    summary = session.get_summary()
    
    # We must custom-tailor the role since role is per-device.
    # To keep it simple, we send standard status, and each client knows their role via the state/cookie,
    # but we can broadcast status updates and the client pulls or we send it.
    # Actually, we can just send standard status update without 'role', and let the client request/poll role,
    # or we send individual roles. For simplicity, we just send system and session summaries.
    await broadcast_message({
        "type": "status_update",
        "timestamp": int(time.time() * 1000),
        "data": {
            "system": stats,
            "session": summary
        }
    })

# Register session hooks to trigger instant WebSocket broadcasts
def register_session_broadcasts(session):
    original_started = session.command_tracker.started_callback
    original_finished = session.command_tracker.finished_callback

    def on_started(command_id):
        if original_started:
            original_started(command_id)
        # Broadcast event
        asyncio.create_task(broadcast_message({
            "type": "command_started",
            "timestamp": int(time.time() * 1000),
            "data": {
                "sessionId": session.session_id,
                "commandId": command_id,
                "startedAt": int(time.time() * 1000),
                "workingDirectory": session.working_directory
            }
        }))
        # Also broadcast full status update
        asyncio.create_task(broadcast_status())

    def on_finished(command_id, exit_code, work_dir):
        if original_finished:
            original_finished(command_id, exit_code, work_dir)
        # Broadcast event
        asyncio.create_task(broadcast_message({
            "type": "command_finished",
            "timestamp": int(time.time() * 1000),
            "data": {
                "sessionId": session.session_id,
                "commandId": command_id,
                "finishedAt": int(time.time() * 1000),
                "exitCode": exit_code,
                "workingDirectory": work_dir,
                "status": "succeeded" if exit_code == 0 else "failed"
            }
        }))
        asyncio.create_task(broadcast_status())

    session.command_tracker.set_callbacks(on_started, on_finished)
