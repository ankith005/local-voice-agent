"""Asking Windows what's on screen, so the assistant can keep out of the way."""
import sys

# SHQueryUserNotificationState results that mean "someone is busy full screen"
QUNS_BUSY, QUNS_RUNNING_D3D_FULL_SCREEN, QUNS_PRESENTATION_MODE = 2, 3, 4


def fullscreen_app_running():
    """True while a full-screen video, game or presentation is in front. False elsewhere or
    if Windows won't say."""
    if sys.platform != "win32":
        return False
    try:
        import ctypes  # noqa: PLC0415
        state = ctypes.c_int(0)
        if ctypes.windll.shell32.SHQueryUserNotificationState(ctypes.byref(state)) != 0:
            return False
        return state.value in (QUNS_BUSY, QUNS_RUNNING_D3D_FULL_SCREEN, QUNS_PRESENTATION_MODE)
    except Exception:
        return False
