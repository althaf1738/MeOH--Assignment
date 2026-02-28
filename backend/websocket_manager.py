from collections import defaultdict
from typing import DefaultDict, Set

from fastapi import WebSocket


class ConnectionManager:
    def __init__(self):
        self.active_connections: DefaultDict[int, Set[WebSocket]] = defaultdict(set)

    def join(self, channel_id: int, websocket: WebSocket):
        self.active_connections[channel_id].add(websocket)

    def leave(self, channel_id: int, websocket: WebSocket):
        if channel_id in self.active_connections:
            self.active_connections[channel_id].discard(websocket)
            if not self.active_connections[channel_id]:
                del self.active_connections[channel_id]

    async def broadcast_channel(self, channel_id: int, payload: dict):
        dead = []
        for ws in list(self.active_connections.get(channel_id, [])):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self.leave(channel_id, ws)
