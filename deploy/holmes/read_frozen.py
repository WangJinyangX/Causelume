"""Read one freeze view only after both request headers have decoded."""

import base64
import binascii
import re
import sys


def main():
    kind, metrics, logs = sys.argv[1:]
    encoded = (metrics, logs)
    if any(not re.fullmatch(r"[A-Za-z0-9_-]+", value) for value in encoded):
        raise SystemExit("Invalid frozen evidence header")
    try:
        decoded = tuple(base64.b64decode(value + "=" * (-len(value) % 4), altchars=b"-_", validate=True)
                        for value in encoded)
    except binascii.Error:
        raise SystemExit("Invalid frozen evidence header") from None
    sys.stdout.buffer.write(decoded[{"metrics": 0, "logs": 1}[kind]])


if __name__ == "__main__":
    main()
