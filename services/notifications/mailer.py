import ipaddress
import logging
import os
import smtplib
import ssl
from email.message import EmailMessage

from services.email.brevo_sender import send_email as send_brevo_email

log = logging.getLogger(__name__)

PROVIDERS = {"brevo", "smtp", "auto", "capture"}
PROVIDER_ERROR = "EMAIL_PROVIDER must be brevo, smtp, auto or capture."
# RFC 2606 and RFC 6761: names kept for testing that never belong to a real inbox. The agents' domain
# (services/agents/config.py, agents.accordai.invalid) and the seed's *.demo.test fixture users are among them.
RESERVED_TLDS = {"test", "example", "invalid", "localhost"}
RESERVED_DOMAINS = ("example.com", "example.net", "example.org")


class MailRefused(RuntimeError):
    """A recipient the mailer will never hand to a provider. `code` is the reason code for logs and refusals."""

    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code


def mask_recipient(email: str) -> str:
    """'first.last+tag@example.com' -> 'f***@e***.com': first letters and the last label only."""
    local, _, domain = (email or "").strip().partition("@")
    host, dot, tld = domain.rpartition(".")
    if not host:
        host, dot, tld = domain, "", ""
    return f"{local[:1]}***@{host[:1]}***{dot}{tld}"


def _split(email: str) -> tuple[str, str]:
    local, _, domain = (email or "").strip().lower().rpartition("@")
    return local, domain.rstrip(".")


def is_reserved_recipient(email: str) -> bool:
    """True when the address is on a domain reserved for testing (RFC 2606, RFC 6761)."""
    domain = _split(email)[1]
    return (domain.rpartition(".")[2] in RESERVED_TLDS
            or any(domain == name or domain.endswith("." + name) for name in RESERVED_DOMAINS))


def _loopback_smtp() -> bool:
    host = os.getenv("SMTP_HOST", "smtp.gmail.com").strip().lower().strip("[]")
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except ValueError:
        return False


def _allowlisted(recipient: str, raw: str) -> bool:
    """An inbox entry also covers its plus-addresses; a domain entry (no local part) matches that exact domain."""
    local, domain = _split(recipient)
    base = local.split("+", 1)[0]
    for entry in (item.strip().lower() for item in raw.split(",")):
        if not entry:
            continue
        entry_local, at, entry_domain = entry.rpartition("@")
        if not at or not entry_local:
            if entry.lstrip("@").rstrip(".") == domain:
                return True
        elif entry_domain.rstrip(".") == domain and entry_local in (local, base):
            return True
    return False


def _capture(recipient: str, subject: str, text: str, reason: str):
    # The body is never logged: it holds a sign-in code, a reset code or a single-use activation link.
    log.info("MAIL_CAPTURED reason=%s to=%s subject=%r body_chars=%d",
             reason, mask_recipient(recipient), subject, len(text or ""))


def _guard(recipient: str, subject: str, text: str) -> bool:
    """Runs before any provider. Raises MailRefused for a reserved test domain; returns True when the message
    was captured (EMAIL_PROVIDER=capture, or EMAIL_ALLOWLIST set and the recipient not on it), so the caller
    sends nothing; returns False to send as before."""
    provider = os.environ.get("EMAIL_PROVIDER", "auto").strip().lower()
    if is_reserved_recipient(recipient):
        # A loopback SMTP host is a sink on this machine (scripts/load_test.py --smtp-sink), not a provider.
        # Agent addresses (.invalid) are refused even there.
        sink = provider == "smtp" and _loopback_smtp() and _split(recipient)[1].rpartition(".")[2] != "invalid"
        if not sink:
            log.warning("MAIL_RECIPIENT_RESERVED provider=%s to=%s", provider or "auto", mask_recipient(recipient))
            raise MailRefused("MAIL_RECIPIENT_RESERVED", "This recipient is on a reserved test domain; nothing was sent.")
    if provider not in PROVIDERS:
        raise RuntimeError(PROVIDER_ERROR)
    if provider == "capture":
        _capture(recipient, subject, text, "provider=capture")
        return True
    allowlist = os.environ.get("EMAIL_ALLOWLIST", "").strip()
    if allowlist and not _allowlisted(recipient, allowlist):
        _capture(recipient, subject, text, "not_allowlisted")
        return True
    return False


def _send_code(recipient: str, code: str, subject: str, label: str, expiry: str):
    text = f"Your {label} is {code}.\n\nIt expires in {expiry}. Do not share this code."
    if _guard(recipient, subject, text):
        return
    provider = os.environ.get("EMAIL_PROVIDER", "auto").strip().lower()
    brevo_key = os.environ.get("BREVO_API_KEY", "").strip()
    if provider == "brevo":
        if not brevo_key:
            raise RuntimeError("EMAIL_PROVIDER=brevo requires BREVO_API_KEY.")
        html = (f"<p>Your {label} is:</p><p><strong style='font-size:32px;letter-spacing:8px'>{code}</strong></p>"
                f"<p>This code expires in <strong>{expiry}</strong>. Never share it.</p>")
        send_brevo_email(recipient=recipient, subject=subject, text=text, html=html)
        return
    if provider == "auto" and brevo_key:
        html = (f"<p>Your {label} is:</p><p><strong style='font-size:32px;letter-spacing:8px'>{code}</strong></p>"
                f"<p>This code expires in <strong>{expiry}</strong>. Never share it.</p>")
        send_brevo_email(recipient=recipient, subject=subject, text=text, html=html)
        return
    username = os.environ.get("SMTP_USER", "").strip()
    # Gmail displays App Passwords in groups separated by spaces; normalize them
    # so either the grouped or ungrouped form works in .env.
    password = os.environ.get("SMTP_PASSWORD", "").replace(" ", "").strip()
    sender = os.environ.get("SMTP_FROM", username).strip()
    if not username or not password or "@" not in sender:
        raise RuntimeError("Configure Brevo or SMTP email settings.")
    message = EmailMessage()
    message["From"] = f"Accounting Intelligence <{sender}>"
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(f"Your {label} is {code}.\n\n"
                        f"It expires in {expiry}. Do not share this code.\n"
                        "If you did not request a reset, ignore this email.")
    message.add_alternative(
        f"<html><body style='font-family:Arial,sans-serif;color:#172033'>"
        f"<h2 style='margin-bottom:8px'>Accounting Intelligence</h2>"
        f"<p>Your {label} is:</p>"
        f"<p style='font-size:32px;font-weight:700;letter-spacing:8px;margin:20px 0;user-select:all'>{code}</p>"
        f"<p>This code expires in <strong>{expiry}</strong>. Select the bold code above to copy it.</p>"
        f"<p style='color:#667085;font-size:13px'>Never share this code. If you did not request it, you can ignore this email.</p>"
        f"</body></html>", subtype="html"
    )
    port = int(os.getenv("SMTP_PORT", "587"))
    smtp_class = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
    # Keep authentication responsive when SMTP is unavailable. The API can
    # return a useful configuration error instead of holding login until the
    # frontend request timeout expires.
    with smtp_class(os.getenv("SMTP_HOST", "smtp.gmail.com"), port, timeout=5) as smtp:
        if port != 465:
            smtp.starttls(context=ssl.create_default_context())
        smtp.login(username, password)
        smtp.send_message(message)


def send_reset_code(recipient: str, code: str):
    _send_code(recipient, code, "Accounting Intelligence password reset code", "password reset code", "10 minutes")


def send_login_code(recipient: str, code: str):
    _send_code(recipient, code, "Your Accounting Intelligence sign-in code", "sign-in code", "60 seconds")


def _deliver(recipient: str, subject: str, text: str, html: str):
    """Send one message through Brevo when configured, otherwise SMTP; the guard runs first."""
    if _guard(recipient, subject, text):
        return
    provider = os.environ.get("EMAIL_PROVIDER", "auto").strip().lower()
    brevo_key = os.environ.get("BREVO_API_KEY", "").strip()
    if provider == "brevo" or (provider == "auto" and brevo_key):
        if not brevo_key:
            raise RuntimeError("EMAIL_PROVIDER=brevo requires BREVO_API_KEY.")
        send_brevo_email(recipient=recipient, subject=subject, text=text, html=html)
        return
    username = os.environ.get("SMTP_USER", "").strip()
    password = os.environ.get("SMTP_PASSWORD", "").replace(" ", "").strip()
    sender = os.environ.get("SMTP_FROM", username).strip()
    if not username or not password or "@" not in sender:
        raise RuntimeError("Configure Brevo or SMTP email settings.")
    message = EmailMessage()
    message["From"] = f"Accounting Intelligence <{sender}>"
    message["To"] = recipient
    message["Subject"] = subject
    message.set_content(text)
    message.add_alternative(html, subtype="html")
    port = int(os.getenv("SMTP_PORT", "587"))
    smtp_class = smtplib.SMTP_SSL if port == 465 else smtplib.SMTP
    with smtp_class(os.getenv("SMTP_HOST", "smtp.gmail.com"), port, timeout=5) as smtp:
        if port != 465:
            smtp.starttls(context=ssl.create_default_context())
        smtp.login(username, password)
        smtp.send_message(message)


ROLE_LABELS = {"local_admin": "Company Admin", "accountant": "Accountant"}


def send_invitation_email(recipient: str, *, name: str, company: str, role: str, link: str, expires: str):
    """Email a single-use activation link. The link is a credential: never log it."""
    from html import escape
    role_label = ROLE_LABELS.get(role, "user")
    subject = f"You're invited to {company} on AccordAI"
    sign_in = ("You will set up an authenticator app the first time you sign in."
               if role == "local_admin" else "Each sign-in also asks for a code emailed to you.")
    text = (f"Hello {name},\n\n"
            f"You have been invited to {company} on AccordAI as {role_label}.\n\n"
            f"Choose your password here (single use, expires {expires}):\n{link}\n\n"
            f"{sign_in}\n\n"
            "If you did not expect this invitation, ignore this email. Never forward this link.")
    html = ("<html><body style='font-family:Arial,sans-serif;color:#172033'>"
            "<h2 style='margin-bottom:8px'>AccordAI</h2>"
            f"<p>Hello {escape(name)},</p>"
            f"<p>You have been invited to <strong>{escape(company)}</strong> as <strong>{role_label}</strong>.</p>"
            f"<p><a href='{escape(link, quote=True)}' style='display:inline-block;padding:10px 18px;"
            "background:#2563eb;color:#fff;border-radius:6px;text-decoration:none'>Set your password</a></p>"
            f"<p>This link works once and expires <strong>{escape(expires)}</strong>.</p>"
            f"<p>{escape(sign_in)}</p>"
            "<p style='color:#667085;font-size:13px'>If you did not expect this invitation, ignore this email. "
            "Never forward this link.</p></body></html>")
    _deliver(recipient, subject, text, html)
