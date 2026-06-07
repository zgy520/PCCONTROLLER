import os
from aiohttp import web
from phone_cmd_control.auth.pairing import pairing_manager
from phone_cmd_control.auth.sessions import session_manager
from phone_cmd_control.auth.middleware import SESSION_COOKIE_NAME
from phone_cmd_control.terminal.manager import session_manager_instance
from phone_cmd_control.monitoring.system_stats import get_system_stats
from phone_cmd_control.actions.registry import execute_action
from phone_cmd_control.logging_setup import logger, log_audit
from phone_cmd_control.security.origin import validate_origin
from phone_cmd_control.config import config

# Store static folder path relative to the app execution
STATIC_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.dirname(os.path.dirname(__file__)))), "static")

async def handle_index(request: web.Request) -> web.StreamResponse:
    index_path = os.path.join(STATIC_DIR, "index.html")
    if os.path.exists(index_path):
        return web.FileResponse(index_path)
    return web.Response(text="Frontend index.html not found.", status=404)

async def handle_pair(request: web.Request) -> web.StreamResponse:
    # Verify origin
    origin = request.headers.get("Origin")
    if not validate_origin(origin):
        return web.json_response({"success": False, "message": "Origin rejected"}, status=403)
        
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"success": False, "message": "Invalid JSON"}, status=400)
        
    code = data.get("code")
    device_id = data.get("deviceId")
    device_name = data.get("deviceName", "Mobile Browser")
    
    if not code or not device_id:
        return web.json_response({"success": False, "message": "配对码和设备ID不能为空。"}, status=400)
        
    # Verify code
    success, message = pairing_manager.verify(
        ip=request.remote,
        code=code,
        device_id=device_id,
        device_name=device_name
    )
    
    if not success:
        return web.json_response({"success": False, "message": message}, status=400)
        
    # Generate session Cookie
    session_id = session_manager.create_session(device_id)
    
    response = web.json_response({
        "success": True,
        "message": "配对成功！",
        "data": {
            "deviceId": device_id,
            "deviceName": device_name
        }
    })
    
    # HttpOnly Cookie settings
    cookie_kwargs = {
        "value": session_id,
        "httponly": True,
        "samesite": "Strict",
        "path": "/",
        "max_age": config.auth.session_ttl_seconds
    }
    
    # Enable secure cookies in HTTPS modes (if Tailscale mode is active and we are routed via proxy/Tailscale Serve)
    # The Tailscale Serve endpoint acts as a reverse proxy, so we can configure cookie security accordingly.
    # To be safe, we allow standard same-origin cookies on LAN/localhost (HTTP), and secure cookies when on Tailscale.
    if config.network.mode == "tailscale":
        cookie_kwargs["secure"] = True
        
    response.set_cookie(SESSION_COOKIE_NAME, **cookie_kwargs)
    return response

async def handle_logout(request: web.Request) -> web.StreamResponse:
    session_id = request.get("session_id")
    device_id = request.get("device_id")
    
    if session_id:
        session_manager.revoke_session(session_id)
        log_audit("logout", device_id=device_id, success=True)
        
    response = web.json_response({"success": True, "message": "已成功退出登录。"})
    response.del_cookie(SESSION_COOKIE_NAME)
    return response

async def handle_status(request: web.Request) -> web.StreamResponse:
    # Full Agent status (needs authentication, enforced by middleware)
    stats = get_system_stats()
    
    # Include CMD session status
    session = session_manager_instance.get_or_create_session()
    session_summary = session.get_summary()
    
    return web.json_response({
        "success": True,
        "data": {
            "system": stats,
            "session": session_summary,
            "role": session_manager_instance.get_role(request["device_id"])
        }
    })

async def handle_history(request: web.Request) -> web.StreamResponse:
    history_list = session_manager_instance.get_history()
    return web.json_response({
        "success": True,
        "data": history_list
    })

async def handle_action(request: web.Request) -> web.StreamResponse:
    # Only the active controller can perform system actions
    device_id = request["device_id"]
    role = session_manager_instance.get_role(device_id)
    if role != "controller":
        return web.json_response({
            "success": False,
            "message": "只有当前控制者才能执行系统操作。"
        }, status=403)
        
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"success": False, "message": "Invalid JSON"}, status=400)
        
    action_id = data.get("action")
    if not action_id:
        return web.json_response({"success": False, "message": "Action ID is required"}, status=400)
        
    # Execute action
    success = execute_action(action_id)
    if success:
        return web.json_response({"success": True, "message": f"操作 {action_id} 执行成功。"})
    else:
        return web.json_response({"success": False, "message": f"操作 {action_id} 执行失败。"}, status=400)

async def handle_processes(request: web.Request) -> web.StreamResponse:
    try:
        processes = session_manager_instance.get_console_processes()
        return web.json_response({
            "success": True,
            "data": processes
        })
    except Exception as e:
        logger.error(f"Failed to get console processes: {e}", exc_info=True)
        return web.json_response({
            "success": False,
            "message": f"获取进程列表失败: {e}"
        }, status=500)

async def handle_attach(request: web.Request) -> web.StreamResponse:
    device_id = request["device_id"]
    role = session_manager_instance.get_role(device_id)
    if role != "controller":
        return web.json_response({
            "success": False,
            "message": "只有当前控制者才能接管外部控制台。"
        }, status=403)
        
    try:
        data = await request.json()
    except Exception:
        return web.json_response({"success": False, "message": "Invalid JSON"}, status=400)
        
    pid = data.get("pid")
    if not pid:
        return web.json_response({"success": False, "message": "PID is required"}, status=400)
        
    try:
        pid = int(pid)
    except ValueError:
        return web.json_response({"success": False, "message": "PID must be an integer"}, status=400)
        
    try:
        session_manager_instance.attach_to_process(pid)
        from phone_cmd_control.web.ws_control import broadcast_status
        await broadcast_status()
        return web.json_response({
            "success": True,
            "message": f"成功接管 PID 为 {pid} 的外部控制台。"
        })
    except PermissionError as e:
        return web.json_response({
            "success": False,
            "message": f"接管失败(权限不足): {e}"
        }, status=400)
    except Exception as e:
        logger.error(f"Failed to attach to process {pid}: {e}", exc_info=True)
        return web.json_response({
            "success": False,
            "message": f"接管失败: {e}"
        }, status=500)

async def handle_detach(request: web.Request) -> web.StreamResponse:
    device_id = request["device_id"]
    role = session_manager_instance.get_role(device_id)
    if role != "controller":
        return web.json_response({
            "success": False,
            "message": "只有当前控制者才能断开外部控制台。"
        }, status=403)
        
    try:
        session_manager_instance.detach()
        from phone_cmd_control.web.ws_control import broadcast_status
        await broadcast_status()
        return web.json_response({
            "success": True,
            "message": "已成功断开外部控制台并恢复默认终端。"
        })
    except Exception as e:
        logger.error(f"Failed to detach session: {e}", exc_info=True)
        return web.json_response({
            "success": False,
            "message": f"断开失败: {e}"
        }, status=500)

def setup_routes(app: web.Application):
    # Base routes
    app.router.add_get("/", handle_index)
    
    # API endpoints
    app.router.add_post("/api/pair", handle_pair)
    app.router.add_post("/api/logout", handle_logout)
    app.router.add_get("/api/status", handle_status)
    app.router.add_get("/api/history", handle_history)
    app.router.add_post("/api/action", handle_action)
    app.router.add_get("/api/processes", handle_processes)
    app.router.add_post("/api/attach", handle_attach)
    app.router.add_post("/api/detach", handle_detach)
    
    # Static files serving under /assets
    assets_path = os.path.join(STATIC_DIR, "assets")
    if os.path.exists(assets_path):
        app.router.add_static("/assets/", assets_path)
    else:
        # Create folder if it doesn't exist
        os.makedirs(assets_path, exist_ok=True)
        app.router.add_static("/assets/", assets_path)

