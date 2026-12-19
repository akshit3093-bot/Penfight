import asyncio
import json
import queue
import ssl
import threading
import websockets


def _make_ssl_context(url):
    if not str(url).startswith("wss://"):
        return None
    try:
        import certifi
        return ssl.create_default_context(cafile=certifi.where())
    except Exception:
        ctx = ssl.create_default_context()
        ctx.check_hostname = False
        ctx.verify_mode = ssl.CERT_NONE
        return ctx


class NetClient:
    """Thread-safe WebSocket client for Pen Fight turn-based online mode."""

    def __init__(self, url="ws://127.0.0.1:8765"):
        self.url = url
        self.in_queue = queue.Queue()
        self.out_queue = queue.Queue()
        self.connected = False
        self.room = None
        self.player_idx = None
        self._stop_event = threading.Event()
        self._thread = None
        self._ws = None
        self._loop = None

    def start(self):
        if self._thread and self._thread.is_alive():
            return
        self._stop_event.clear()
        self._thread = threading.Thread(target=self._run_thread, daemon=True)
        self._thread.start()

    def stop(self):
        """Signal the socket thread to close. Safe to call from the game thread."""
        self._stop_event.set()
        self.connected = False
        loop = self._loop
        ws = self._ws
        if loop is not None and ws is not None:
            try:
                asyncio.run_coroutine_threadsafe(ws.close(), loop)
            except Exception:
                pass

    def send(self, payload):
        if not isinstance(payload, dict):
            return
        self.out_queue.put(payload)

    def poll(self):
        msgs = []
        while True:
            try:
                msgs.append(self.in_queue.get_nowait())
            except queue.Empty:
                break
        return msgs

    def create_room(self):
        self.send({"type": "create"})

    def join_room(self, code):
        self.send({"type": "join", "room": str(code).strip()})

    def send_leave(self):
        """Intentional quit — relay tells the other player they chickened out."""
        self.send({"type": "leave", "player": self.player_idx})

    def send_pick(self, pen_id):
        self.send({"type": "pick", "player": self.player_idx, "pen_id": pen_id})

    def send_cap_toggle(self):
        self.send({"type": "cap_toggle", "player": self.player_idx})

    def send_shot(self, grab_xy, pull_xy):
        self.send({
            "type": "shot",
            "player": self.player_idx,
            "grab": [round(float(grab_xy[0]), 2), round(float(grab_xy[1]), 2)],
            "pull": [round(float(pull_xy[0]), 2), round(float(pull_xy[1]), 2)],
        })

    def send_settle(self, payload):
        """Optional helper. main.py usually builds the full settle dict and uses send()."""
        if isinstance(payload, dict):
            body = dict(payload)
            body["type"] = "settle"
            if "player" not in body:
                body["player"] = self.player_idx
            self.send(body)

    def send_rematch(self):
        self.send({"type": "rematch", "player": self.player_idx})

    def _run_thread(self):
        asyncio.run(self._ws_loop())

    async def _ws_loop(self):
        self._loop = asyncio.get_running_loop()
        ssl_ctx = _make_ssl_context(self.url)
        try:
            async with websockets.connect(
                self.url,
                ssl=ssl_ctx,
                open_timeout=60,
                ping_interval=20,
                ping_timeout=20,
                close_timeout=3,
            ) as ws:
                self._ws = ws
                self.connected = True
                self.in_queue.put({"type": "connected"})

                recv_task = asyncio.create_task(self._recv_loop(ws))
                send_task = asyncio.create_task(self._send_loop(ws))

                _, pending = await asyncio.wait(
                    {recv_task, send_task},
                    return_when=asyncio.FIRST_COMPLETED,
                )
                for task in pending:
                    task.cancel()
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass
        except Exception as exc:
            self.in_queue.put({"type": "error", "message": f"{type(exc).__name__}: {exc}"})
        finally:
            self._ws = None
            self.connected = False
            self.in_queue.put({"type": "disconnected"})

    async def _recv_loop(self, ws):
        async for raw in ws:
            try:
                msg = json.loads(raw)
            except Exception:
                continue
            if not isinstance(msg, dict):
                continue
            mtype = msg.get("type")
            if mtype in ("created", "ready"):
                self.room = msg.get("room")
                if msg.get("player") is not None:
                    self.player_idx = msg.get("player")
            self.in_queue.put(msg)

    async def _send_loop(self, ws):
        while not self._stop_event.is_set():
            try:
                payload = self.out_queue.get_nowait()
            except queue.Empty:
                await asyncio.sleep(0.02)
                continue
            try:
                await ws.send(json.dumps(payload))
            except Exception:
                break
        try:
            await ws.close()
        except Exception:
            pass
