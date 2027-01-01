from uuid import UUID
from fastapi import WebSocket


class ConnectionManager:
    def __init__(self):
        # Maps user UUID -> list of active WebSocket connections (supports multiple devices)
        self.active_connections: dict[UUID, list[WebSocket]] = {}

    async def connect(self, user_id: UUID, websocket: WebSocket):
        await websocket.accept()
        self.active_connections.setdefault(user_id, []).append(websocket)

    def disconnect(self, user_id: UUID, websocket: WebSocket):
        connections = self.active_connections.get(user_id)
        if connections and websocket in connections:
            connections.remove(websocket)
            if not connections:
                self.active_connections.pop(user_id, None)

    async def send_to_user(self, user_id: UUID, payload: dict):
        connections = self.active_connections.get(user_id, [])
        dead_sockets = []
        for ws in connections:
            try:
                await ws.send_json(payload)
            except Exception:
                dead_sockets.append(ws)
        for ws in dead_sockets:
            self.disconnect(user_id, ws)


manager = ConnectionManager()
