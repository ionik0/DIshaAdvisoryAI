"""One isolated Python process per app because both packages are named app."""

import sys


def offline(event, args):
    # Windows uses loopback sockets for asyncio's internal wake-up pipe.
    if event == "socket.connect" and isinstance(args[1], tuple) and args[1][0] in ("127.0.0.1", "::1"):
        return
    if event in {"socket.connect", "socket.getaddrinfo", "socket.sendto"}:
        raise RuntimeError("Network access disabled during offline evaluation")


if __name__ == "__main__":
    sys.addaudithook(offline)
    import pytest

    sys.exit(pytest.main(sys.argv[1:]))
