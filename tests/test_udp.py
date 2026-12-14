import errno
import socket
import unittest
from types import SimpleNamespace as NS
from unittest.mock import Mock, patch

from aa_voice.udp import bound_socket, port_range, voice_client_class


class UDPTests(unittest.TestCase):
    def test_optional_and_validation(self):
        self.assertIsNone(voice_client_class())
        self.assertEqual(port_range(62000, 62015), (62000, 62015))
        for pair in ((62000, None), (None, 62000), (80, 80), (62015, 62000),
                     (62000, 62016), (65535, 65536), ("62000", 62001)):
            with self.subTest(pair=pair), self.assertRaises(ValueError):
                port_range(*pair)

    def test_occupied_port_fallback_and_exhaustion(self):
        first, second = Mock(), Mock()
        first.bind.side_effect = OSError(errno.EADDRINUSE, "busy")
        with patch('aa_voice.udp.socket.socket', side_effect=[first, second]):
            self.assertIs(bound_socket(62000, 62001), second)
        first.close.assert_called_once()
        second.bind.assert_called_once_with(('0.0.0.0', 62001))
        second.setblocking.assert_called_once_with(False)
        with patch('aa_voice.udp.socket.socket', return_value=first):
            with self.assertRaises(OSError) as exc:
                bound_socket(62000, 62000)
        self.assertEqual(exc.exception.errno, errno.EADDRINUSE)

    def test_other_socket_errors_close_and_propagate(self):
        sock = Mock()
        sock.bind.side_effect = PermissionError(errno.EACCES, 'denied')
        with patch('aa_voice.udp.socket.socket', return_value=sock) as create:
            with self.assertRaises(PermissionError):
                bound_socket(62000, 62001)
        sock.close.assert_called_once()
        create.assert_called_once()

    def test_real_udp_socket_is_bound_and_reusable(self):
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as probe:
            probe.bind(('0.0.0.0', 0))
            port = probe.getsockname()[1]
        with bound_socket(port, port) as sock:
            self.assertEqual(sock.getsockname()[1], port)
            self.assertFalse(sock.getblocking())
            with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as peer:
                peer.sendto(b'test', ('127.0.0.1', port))
                import select
                self.assertTrue(select.select([sock], [], [], 2)[0])
                self.assertEqual(sock.recv(32), b'test')
        with bound_socket(port, port):
            pass

    def test_version_guard(self):
        with patch('aa_voice.udp.version', return_value='2.9.0'):
            with self.assertRaises(RuntimeError):
                voice_client_class(62000, 62015)

    def test_custom_state_rebinds_before_reader_resumes(self):
        class BaseState:
            def __init__(self, client, *, hook):
                self.client, self.hook = client, hook
                self.socket = None
                self._socket_reader = Mock()

        class BaseClient:
            _recv_hook = object()

        modules = {'discord': NS(VoiceClient=BaseClient),
                   'discord.voice': NS(),
                   'discord.voice.state': NS(VoiceConnectionState=BaseState)}
        with patch.dict('sys.modules', modules), patch('aa_voice.udp.version', return_value='2.8.1'):
            cls = voice_client_class(62000, 62015)
        client = cls()
        state = client.create_connection_state()
        first, second = Mock(), Mock()
        first.getsockname.return_value = ('0.0.0.0', 62000)
        second.getsockname.return_value = ('0.0.0.0', 62001)
        with patch('aa_voice.udp.bound_socket', side_effect=[first, second]) as bind:
            state._socket_reader.resume.side_effect = lambda: self.assertIsNotNone(state.socket)
            state._create_socket()
            self.assertIs(state.socket, first)
            state._create_socket()
            self.assertIs(state.socket, second)
            self.assertEqual(bind.call_count, 2)
        first.close.assert_called_once()
        second.close.assert_not_called()
        self.assertEqual(state._socket_reader.resume.call_count, 2)
        self.assertIs(state.hook, client._recv_hook)

    def test_member_disconnect_without_audio_reader(self):
        class MissingReader:
            def __bool__(self):
                return False

        class BaseClient:
            pass

        modules = {'discord': NS(VoiceClient=BaseClient),
                   'discord.voice': NS(),
                   'discord.voice.state': NS(VoiceConnectionState=object)}
        with patch.dict('sys.modules', modules), patch('aa_voice.udp.version', return_value='2.8.1'):
            cls = voice_client_class(62000, 62015)

        client = cls()
        client._reader = MissingReader()
        client._id_to_ssrc = {10: 100, 20: 200}
        client._ssrc_to_id = {100: 10, 200: 20}
        client._remove_ssrc(user_id=10)
        client._remove_ssrc(user_id=10)
        self.assertEqual(client._id_to_ssrc, {20: 200})
        self.assertEqual(client._ssrc_to_id, {200: 20})

        client._reader = Mock()
        client._remove_ssrc(user_id=20)
        client._reader.speaking_timer.drop_ssrc.assert_called_once_with(200)
        self.assertEqual(client._id_to_ssrc, {})
        self.assertEqual(client._ssrc_to_id, {})
