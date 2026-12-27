"""Where email is sent from. An owner can set a mailbox in Administration > Settings (the password is stored
encrypted); otherwise the server's .env settings are used."""
import ipaddress
import re
from dataclasses import dataclass
from email.utils import formataddr, parseaddr
from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from .config import get_settings
from .security import decrypt, encrypt
from .site import private_row, save_row

KEY = 4  # site_settings row
ADDRESS = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")
PRESETS = [
    {"key": "zoho_in", "label": "Zoho Mail (India accounts)", "host": "smtp.zoho.in", "port": 465, "security": "ssl",
     "help": "Use the full email address as the username. With two-step login on, make an app password in Zoho Mail > Settings > Security."},
    {"key": "zoho", "label": "Zoho Mail (other regions)", "host": "smtp.zoho.com", "port": 465, "security": "ssl",
     "help": "Use the full email address as the username, and an app password if two-step login is on."},
    {"key": "google", "label": "Google Workspace", "host": "smtp.gmail.com", "port": 587, "security": "starttls",
     "help": "Turn on 2-Step Verification for the mailbox, then create an app password at myaccount.google.com/apppasswords and use it here."},
    {"key": "microsoft", "label": "Microsoft 365", "host": "smtp.office365.com", "port": 587, "security": "starttls",
     "help": "An administrator must allow 'Authenticated SMTP' for this mailbox in the Microsoft 365 admin centre."},
    {"key": "builtin", "label": "This server's built-in mail service", "host": "mail", "port": 25, "security": "none",
     "help": "Needs COMPOSE_PROFILES=mail on the server and the DNS records from deploy/mail-dns.sh. No username or password."},
]


@dataclass
class Mail:
    host: str
    port: int
    security: str
    username: str
    password: str
    from_name: str
    from_address: str
    reply_to: str
    source: str  # admin | server

    @property
    def from_header(self) -> str:
        return formataddr((self.from_name, self.from_address)) if self.from_name else self.from_address


def _plain(enc: str | None) -> str:
    try:
        return decrypt(enc) if enc else ""
    except Exception:  # SECRET_KEY changed since it was saved
        return ""


def current() -> Mail:
    row = private_row(KEY)
    if row.get("host"):
        return Mail(row["host"], int(row["port"]), row["security"], row.get("username", ""), _plain(row.get("password")),
                    row.get("from_name", ""), row["from_address"], row.get("reply_to", ""), "admin")
    s = get_settings()
    name, address = parseaddr(s.mail_from)
    return Mail(s.smtp_host, s.smtp_port, s.smtp_security, s.smtp_user, s.smtp_password, name, address or s.mail_from, "", "server")


def safe_host(host: str) -> str:
    """Only real mail servers on the internet, or the built-in one. Stops the setting being used to probe the private network."""
    host = host.strip().lower().rstrip(".")
    if host == "mail":
        return host
    try:
        ip = ipaddress.ip_address(host)
        if not ip.is_global:
            raise ValueError("Use the mail server's public name, such as smtp.zoho.in.")
        return host
    except ValueError as e:
        if "public name" in str(e):
            raise
    if host in ("localhost",) or host.endswith((".local", ".internal", ".localhost")) or "." not in host or not re.fullmatch(r"[a-z0-9.-]{3,253}", host):
        raise ValueError("Use the mail server's public name, such as smtp.zoho.in.")
    return host


class MailIn(BaseModel):
    host: str = Field(min_length=3, max_length=253)
    port: int
    security: Literal["starttls", "ssl", "none"]
    username: str = Field("", max_length=200)
    password: str = Field("", max_length=300)  # blank keeps the saved one
    from_name: str = Field("", max_length=80)
    from_address: str = Field(max_length=200)
    reply_to: str = Field("", max_length=200)

    @field_validator("host")
    @classmethod
    def host_ok(cls, v):
        return safe_host(v)

    @field_validator("port")
    @classmethod
    def port_ok(cls, v):
        if v not in (25, 465, 587, 2525):
            raise ValueError("Mail servers use port 465 (SSL), 587 (STARTTLS), 25 or 2525.")
        return v

    @field_validator("from_address", "reply_to")
    @classmethod
    def address_ok(cls, v):
        v = v.strip()
        if v and not ADDRESS.match(v):
            raise ValueError("Enter an email address, such as prep@gyaanlytics.com.")
        return v

    @field_validator("from_name")
    @classmethod
    def name_ok(cls, v):
        if re.search(r"[<>\"\r\n@]", v):
            raise ValueError("The sender name can't contain < > \" @ or line breaks.")
        return v.strip()

    @model_validator(mode="after")
    def consistent(self):
        if self.security == "none" and self.host != "mail":
            raise ValueError("Unencrypted sending is only allowed to the built-in mail service. Use SSL or STARTTLS.")
        if self.host != "mail" and not self.username:
            raise ValueError("Enter the mailbox's username, usually its full email address.")
        return self


def resolve(body: MailIn) -> Mail:
    """The settings to use, filling a blank password from the saved one when it's for the same server and mailbox."""
    row = private_row(KEY)
    password = body.password
    if not password and row.get("host") == body.host and row.get("username") == body.username:
        password = _plain(row.get("password"))
    return Mail(body.host, body.port, body.security, body.username.strip(), password, body.from_name, body.from_address, body.reply_to, "admin")


def save(db, body: MailIn):
    m = resolve(body)
    if m.host != "mail" and not m.password:
        raise ValueError("Enter the mailbox password or app password.")
    save_row(db, KEY, {"host": m.host, "port": m.port, "security": m.security, "username": m.username, "password": encrypt(m.password) if m.password else "",
                       "from_name": m.from_name, "from_address": m.from_address, "reply_to": m.reply_to})


def reset(db):
    save_row(db, KEY, {})


def public(m: Mail) -> dict:
    return {"host": m.host, "port": m.port, "security": m.security, "username": m.username, "has_password": bool(m.password),
            "from_name": m.from_name, "from_address": m.from_address, "reply_to": m.reply_to, "source": m.source}
