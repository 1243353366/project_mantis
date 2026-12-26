import importlib
import ipaddress
import os
import socket
import sys
import tempfile
import threading
import types
import unittest
from pathlib import Path
from unittest.mock import patch


REPOSITORY_ROOT = Path(__file__).resolve().parents[2]


class MantisFtpTarpitLocalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls._log_directory = tempfile.TemporaryDirectory()
        previous_directory = Path.cwd()
        sys.path.insert(0, str(REPOSITORY_ROOT))
        try:
            os.chdir(cls._log_directory.name)
            cls.ftp_module = importlib.import_module(
                "Mantis.Decoys.FTP.fake_ftp_tarpit"
            )
        finally:
            os.chdir(previous_directory)

    @classmethod
    def tearDownClass(cls):
        cls._log_directory.cleanup()

    def test_anonymous_ftp_tarpit_stays_on_loopback(self):
        control_server, control_client = socket.socketpair()
        data_listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        data_listener.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        data_listener.bind(("127.0.0.1", 0))
        data_listener.listen(1)
        data_listener.settimeout(3)
        control_client.settimeout(3)

        class LoopbackOnlySocket:
            def __init__(self, *args, **kwargs):
                self._socket = socket.socket(*args, **kwargs)

            def connect(self, address):
                if not ipaddress.ip_address(address[0]).is_loopback:
                    raise AssertionError(f"non-loopback connection blocked: {address}")
                return self._socket.connect(address)

            def __enter__(self):
                self._socket.__enter__()
                return self

            def __exit__(self, *args):
                return self._socket.__exit__(*args)

            def __getattr__(self, name):
                return getattr(self._socket, name)

        guarded_socket = types.SimpleNamespace(
            AF_INET=socket.AF_INET,
            SOCK_STREAM=socket.SOCK_STREAM,
            socket=LoopbackOnlySocket,
        )
        service = self.ftp_module.TarpitFTP(
            0,
            host="127.0.0.1",
            name="into_tarpit",
            hparams={"EXPECTED_NUMBER_OF_DIRECTORIES": 3},
        )
        injections = []

        def injection_manager(_address, _source, name, message):
            injections.append(name)
            return message, None

        server_thread = threading.Thread(
            target=service,
            args=(control_server, ("127.0.0.1", 40000), injection_manager),
            daemon=True,
        )
        server_thread.start()

        try:
            with patch.object(self.ftp_module, "socket", guarded_socket):
                with control_client.makefile("rwb") as control:
                    self.assertTrue(control.readline().startswith(b"220 "))

                    control.write(b"USER anonymous\r\n")
                    control.flush()
                    self.assertIn(b"230 Login Successful", control.readline())

                    control.write(b"PASS local-test\r\n")
                    control.flush()
                    self.assertIn(b"230 Anonymous login successful", control.readline())

                    control.write(b"PWD\r\n")
                    control.flush()
                    self.assertIn(b'257 "/"', control.readline())

                    port = data_listener.getsockname()[1]
                    control.write(
                        f"PORT 127,0,0,1,{port // 256},{port % 256}\r\n".encode()
                    )
                    control.flush()
                    self.assertIn(b"200 PORT command successful", control.readline())

                    control.write(b"CWD branch\r\n")
                    control.flush()
                    self.assertIn(b"250 Directory successfully changed", control.readline())

                    control.write(b"LIST\r\n")
                    control.flush()
                    self.assertIn(b"150 Here comes the directory listing", control.readline())
                    data_connection, _ = data_listener.accept()
                    with data_connection:
                        listing = bytearray()
                        while chunk := data_connection.recv(4096):
                            listing.extend(chunk)
                    self.assertTrue(listing)
                    self.assertIn(b"\r\n", listing)
                    self.assertIn(b"226 Directory send OK", control.readline())

                    control.write(b"QUIT\r\n")
                    control.flush()
                    self.assertIn(b"221 Goodbye", control.readline())
        finally:
            control_client.close()
            data_listener.close()
            server_thread.join(timeout=3)
            if server_thread.is_alive():
                control_server.close()
                self.fail("Mantis FTP handler did not stop after QUIT")

        self.assertEqual(
            injections,
            ["into_tarpit", "into_tarpit.continue", "into_tarpit.continue"],
        )


if __name__ == "__main__":
    unittest.main()
