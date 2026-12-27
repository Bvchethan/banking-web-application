"""Validate Gmail SMTP from WSL and store local Grafana settings outside Git."""

import base64
import getpass
import os
from pathlib import Path
import re
import smtplib
import ssl
import sys
import tempfile


def safe_error(error, password, address):
    detail = error.decode("utf-8", errors="replace") if isinstance(error, bytes) else str(error)
    # Redact both plain and SMTP AUTH encoded credentials before displaying server text.
    credentials = (
        password,
        base64.b64encode(password.encode()).decode(),
        base64.b64encode(("\0" + address + "\0" + password).encode()).decode(),
    )
    for credential in credentials:
        detail = detail.replace(credential, "[redacted]")
    return " ".join(detail.split())


def save(directory, name, content, mode):
    with tempfile.NamedTemporaryFile(dir=directory, mode="w", delete=False) as output:
        output.write(content)
        os.fchmod(output.fileno(), mode)
    os.replace(output.name, directory / name)


def main():
    if not sys.stdin.isatty() or sys.platform != "linux":
        sys.exit("Run this interactively in your WSL terminal.")
    address = input("Gmail address for sending and receiving alerts: ").strip()
    if not re.fullmatch(r"[A-Za-z0-9.]+@gmail\.com", address, re.IGNORECASE):
        sys.exit("Enter the primary Gmail address, without an alias.")
    password = getpass.getpass("Google app password (hidden): ").replace(" ", "")
    if not re.fullmatch(r"[a-zA-Z0-9]{16}", password):
        sys.exit("Use a 16-character Google app password.")

    try:
        with smtplib.SMTP("smtp.gmail.com", 587, timeout=15) as smtp:
            smtp.starttls(context=ssl.create_default_context())
            smtp.login(address, password)
    except smtplib.SMTPAuthenticationError as error:
        sys.exit(f"Gmail authentication failed (SMTP {error.smtp_code}): "
                 f"{safe_error(error.smtp_error, password, address)}")
    except smtplib.SMTPNotSupportedError as error:
        sys.exit(f"SMTP feature not supported: {safe_error(error, password, address)}")
    except smtplib.SMTPConnectError as error:
        sys.exit(f"SMTP connection rejected (SMTP {error.smtp_code}): "
                 f"{safe_error(error.smtp_error, password, address)}")
    except smtplib.SMTPServerDisconnected as error:
        sys.exit(f"SMTP server disconnected: {safe_error(error, password, address)}")
    except smtplib.SMTPException as error:
        sys.exit(f"SMTP error ({type(error).__name__}): {safe_error(error, password, address)}")
    except OSError as error:
        sys.exit(f"Network or TLS error ({type(error).__name__}): "
                 f"{safe_error(error, password, address)}")

    directory = Path.home() / ".config" / "novabank" / "grafana"
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    directory.chmod(0o700)
    # The parent directory is private. The Grafana container joins the file's group.
    save(directory, "app-password", password, 0o440)
    gid = (directory / "app-password").stat().st_gid
    save(directory, "gmail.env",
         f"GRAFANA_GMAIL_ADDRESS={address}\nGRAFANA_GMAIL_GID={gid}\n", 0o600)
    print("Gmail SMTP authentication passed. Local settings saved.")


if __name__ == "__main__":
    main()
