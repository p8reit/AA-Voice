"""Optional fixed local UDP binding for the PyCord 2.8.1 voice transport."""
import errno
import logging
import socket
from importlib.metadata import version

log = logging.getLogger(__name__)
SUPPORTED_PYCORD = "2.8.1"


def port_range(first, last):
    if first is None and last is None:
        return None
    if (type(first) is not int or type(last) is not int
            or not 1024 <= first <= last <= 65535 or last - first >= 16):
        raise ValueError("AA-Voice requires both UDP port settings, covering 1–16 unprivileged ports")
    return first, last


def bound_socket(first, last):
    for port in range(first, last + 1):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.bind(("0.0.0.0", port))
            sock.setblocking(False)
            return sock
        except OSError as exc:
            sock.close()
            if exc.errno != errno.EADDRINUSE:
                raise
    raise OSError(errno.EADDRINUSE, f"No available AA-Voice UDP port in {first}–{last}")


def voice_client_class(first=None, last=None):
    ports = port_range(first, last)
    if ports is None:
        return None
    if version("py-cord") != SUPPORTED_PYCORD:
        raise RuntimeError(f"Fixed UDP binding requires reviewed PyCord {SUPPORTED_PYCORD}")

    from discord import VoiceClient
    from discord.voice.state import VoiceConnectionState

    class BoundVoiceState(VoiceConnectionState):
        def _create_socket(self):
            # Match PyCord's socket lifecycle: bind before publishing the socket
            # or resuming the reader. This also applies to replacement sockets.
            try:
                sock = bound_socket(*ports)
            except OSError:
                log.exception("AA-Voice could not bind UDP ports %s–%s", *ports)
                raise
            previous = self.socket
            self.socket = sock
            if previous:
                previous.close()
            self._socket_reader.resume()
            log.info("AA-Voice UDP bound to local port %s", sock.getsockname()[1])

    class BoundVoiceClient(VoiceClient):
        def _remove_ssrc(self, *, user_id):
            # PyCord 2.8.1 assumes an audio receiver exists on client_disconnect.
            # Playback-only clients have a falsy MISSING reader instead.
            ssrc = self._id_to_ssrc.pop(user_id, None)
            if ssrc is not None:
                if self._reader:
                    self._reader.speaking_timer.drop_ssrc(ssrc)
                self._ssrc_to_id.pop(ssrc, None)

        def create_connection_state(self):
            return BoundVoiceState(self, hook=self._recv_hook)

    return BoundVoiceClient
