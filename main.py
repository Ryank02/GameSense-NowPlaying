import asyncio
import json
import os
import time
import requests
from winrt.windows.media.control import (
    GlobalSystemMediaTransportControlsSession as Session,
    GlobalSystemMediaTransportControlsSessionManager as SessionManager,
    GlobalSystemMediaTransportControlsSessionPlaybackStatus as PlaybackStatus,
    CurrentSessionChangedEventArgs,
    MediaPropertiesChangedEventArgs,
)


# ---- Load user config ----
CONFIG_FILE = os.path.join(os.path.dirname(__file__), "config.json")
with open(CONFIG_FILE, "r", encoding="utf-8") as f:
    user_config = json.load(f)

OLED_WIDTH = user_config.get("oled_width", 20)
SCROLL_DELAY = user_config.get("scroll_delay", 0.5)
SCROLL_PAUSE = user_config.get("scroll_pause", 1.5)
HEARTBEAT_INTERVAL = user_config.get("heartbeat_interval", 5)


# ---- Game / Engine config ----
gameDisplayName = "NowPlaying"
developer = "Ryank02"
gameName = "NOWPLAYING"
event = "UPDATE"

httpHeaders = {"Content-Type": "application/json"}

CORE_CONFIG_PATH = os.path.join(
    os.getenv("PROGRAMDATA", r"C:\\ProgramData"),
    r"SteelSeries\SteelSeries Engine 3\coreProps.json",
)
with open(CORE_CONFIG_PATH, "r", encoding="utf-8") as f:
    core_config = json.load(f)
urlBase = f"http://{core_config['address']}"


# ---- Global state ----
_event_counter = 0
_last_pair = ("", "")
_last_when = 0.0
_DEBOUNCE_S = 0.25

_bind_lock = asyncio.Lock()
_current_session = None
_media_cb_token = None
_play_cb_token = None

_scroll_task = None
_scroll_stop_event = None


# ---- Utility ----
def _post(path: str, payload: dict):
    try:
        resp = requests.post(f"{urlBase}{path}", json=payload, timeout=5)
        print(f"[HTTP] POST {path} -> {resp.status_code}", flush=True)
        return resp
    except Exception as e:
        print(f"[HTTP ERROR] {path}: {e}", flush=True)


def _format_scroll_frames(text: str, width: int = OLED_WIDTH, pad: int = 5):
    if len(text) <= width:
        return [text]
    padded = text + " " * pad
    return [padded[i : i + width] for i in range(len(padded) - width + 1)]


# ---- SteelSeries REST helpers ----
def registerGame():
    _post("/remove_game", {"game": gameName})
    payload = {
        "game": gameName,
        "game_display_name": gameDisplayName,
        "developer": developer,
        "deinitialize_timer_length_ms": 60000,
    }
    _post("/game_metadata", payload)


def bindGame():
    payload = {
        "game": gameName,
        "event": event,
        "handlers": [
            {
                "device-type": "screened",
                "mode": "screen",
                "zone": "one",
                "datas": [
                    {
                        "lines": [
                            {"has-text": True, "context-frame-key": "line1"},
                            {"has-text": True, "context-frame-key": "line2"},
                        ]
                    }
                ],
            }
        ],
    }
    _post("/bind_game_event", payload)


def sendEvent(line1, line2):
    global _event_counter
    payload = {
        "game": gameName,
        "event": event,
        "device-type": "screened",
        "mode": "screen",
        "zone": "one",
        "data": {
            "value": _event_counter,
            "frame": {"line1": line1 or "", "line2": line2 or ""},
        },
    }
    _event_counter += 1
    _post("/game_event", payload)


def heartbeat():
    _post("/game_heartbeat", {"game": gameName})


# ---- Async wrappers ----
async def sendEvent_async(line1, line2):
    await asyncio.to_thread(sendEvent, line1, line2)


async def heartbeat_async():
    await asyncio.to_thread(heartbeat)


# ---- Scrolling handler ----
async def scroll_loop(title: str, artist: str):
    global _scroll_stop_event

    frames_title = _format_scroll_frames(title, OLED_WIDTH)
    frames_artist = _format_scroll_frames(artist, OLED_WIDTH)
    length = max(len(frames_title), len(frames_artist))

    pos = 0
    while not _scroll_stop_event.is_set():
        frame_title = frames_title[pos % len(frames_title)]
        frame_artist = frames_artist[pos % len(frames_artist)]
        await sendEvent_async(frame_title, frame_artist)

        if pos % length == 0 or (pos % length) == length - 1:
            await asyncio.sleep(SCROLL_PAUSE)
        else:
            await asyncio.sleep(SCROLL_DELAY)

        pos += 1


def stop_scroll():
    global _scroll_task, _scroll_stop_event
    if _scroll_task:
        _scroll_stop_event.set()
        _scroll_task.cancel()
    _scroll_task = None
    _scroll_stop_event = None


def start_scroll(title: str, artist: str):
    global _scroll_task, _scroll_stop_event
    stop_scroll()
    _scroll_stop_event = asyncio.Event()
    _scroll_task = asyncio.create_task(scroll_loop(title, artist))


# ---- Media handling ----
async def handleMediaChanged(session: Session) -> None:
    global _last_pair, _last_when

    if session is None:
        await sendEvent_async("", "")
        stop_scroll()
        return

    playback_info = session.get_playback_info()
    if playback_info.playback_status != PlaybackStatus.PLAYING:
        print(f"[MEDIA] Ignoring update, status={playback_info.playback_status}", flush=True)
        stop_scroll()
        await sendEvent_async("", "")
        return

    props = await session.try_get_media_properties_async()
    title = (props.title or "").strip()
    artist = (props.artist or "").strip()
    pair = (title, artist)

    now = time.monotonic()
    if pair == _last_pair and (now - _last_when) < _DEBOUNCE_S:
        return
    _last_pair, _last_when = pair, now

    print(f"[MEDIA] {title} - {artist}", flush=True)

    if len(title) > OLED_WIDTH or len(artist) > OLED_WIDTH:
        start_scroll(title, artist)
    else:
        stop_scroll()
        await sendEvent_async(title, artist)


# ---- Session handling ----
async def handleSessionChanged(manager: SessionManager) -> None:
    global _current_session, _media_cb_token, _play_cb_token

    async with _bind_lock:
        session = manager.get_current_session()

        if _media_cb_token and _current_session:
            try:
                _current_session.remove_media_properties_changed(_media_cb_token)
                print("[MEDIA] Removed old callback", flush=True)
            except Exception:
                pass
            _media_cb_token = None
            _current_session = None

        if _play_cb_token and _current_session:
            try:
                _current_session.remove_playback_info_changed(_play_cb_token)
                print("[MEDIA] Removed old callback", flush=True)
            except Exception:
                pass
            _play_cb_token = None
            _current_session = None

        if session is None:
            await sendEvent_async("", "")
            stop_scroll()
            return

        loop = asyncio.get_running_loop()

        def media_properties_changed(
            s: Session, args: MediaPropertiesChangedEventArgs
        ) -> None:
            loop.call_soon_threadsafe(
                asyncio.create_task, handleMediaChanged(s)
            )

        tok = session.add_media_properties_changed(media_properties_changed)
        _media_cb_token = tok

        def playback_info_changed(
            s: Session, args: MediaPropertiesChangedEventArgs
        ) -> None:
            loop.call_soon_threadsafe(
                asyncio.create_task, handleMediaChanged(s)
            )

        tok = session.add_playback_info_changed(playback_info_changed)
        _play_cb_token = tok

        _current_session = session
        print("[MEDIA] Added new callback", flush=True)

    await handleMediaChanged(session)


# ---- Heartbeat loop ----
async def heartbeat_loop():
    while True:
        try:
            await heartbeat_async()
            print(f"[HB] sent @ {time.strftime('%H:%M:%S')}", flush=True)
        except Exception as e:
            print(f"[HB ERROR] {e}", flush=True)
        await asyncio.sleep(HEARTBEAT_INTERVAL)


# ---- Startup ----
async def startGame():
    loop = asyncio.get_running_loop()
    manager = await SessionManager.request_async()

    def on_session_changed(
        mgr: SessionManager, args: CurrentSessionChangedEventArgs
    ) -> None:
        loop.call_soon_threadsafe(
            asyncio.create_task, handleSessionChanged(mgr)
        )

    token = manager.add_current_session_changed(on_session_changed)

    try:
        await handleSessionChanged(manager)
        asyncio.create_task(heartbeat_loop())
        await asyncio.Event().wait()
    finally:
        manager.remove_current_session_changed(token)
        if _media_cb_token and _current_session:
            try:
                _current_session.remove_media_properties_changed(_media_cb_token)
            except Exception:
                pass
        stop_scroll()


# ---- Entrypoint ----
if __name__ == "__main__":
    registerGame()
    bindGame()
    asyncio.run(startGame())
