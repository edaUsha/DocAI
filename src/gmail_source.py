import base64
from dataclasses import dataclass
from pathlib import Path

from google.auth.exceptions import RefreshError
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

SCOPES = ["https://www.googleapis.com/auth/gmail.readonly"]  # read-only: cannot send or delete
CREDENTIALS_FILE = Path("credentials.json")
TOKEN_FILE = Path("token.json")
MAX_PDF_BYTES = 10 * 1024 * 1024  # skip attachments over 10 MB


class GmailError(Exception):
    """Raised when we can't fetch invoices from Gmail."""


@dataclass
class EmailAttachment:
    filename: str
    data: bytes
    message_id: str


def _get_credentials() -> Credentials:
    creds = None
    if TOKEN_FILE.exists():
        try:
            creds = Credentials.from_authorized_user_file(str(TOKEN_FILE), SCOPES)
        except ValueError:
            creds = None  # damaged token file: sign in again

    if creds and creds.valid:
        return creds

    if creds and creds.expired and creds.refresh_token:
        try:
            creds.refresh(Request())
            TOKEN_FILE.write_text(creds.to_json())
            return creds
        except RefreshError:
            # Expired or revoked (tokens last 7 days while the app is in Testing mode)
            TOKEN_FILE.unlink(missing_ok=True)

    if not CREDENTIALS_FILE.exists():
        raise GmailError("credentials.json was not found in the project folder.")

    flow = InstalledAppFlow.from_client_secrets_file(str(CREDENTIALS_FILE), SCOPES)
    creds = flow.run_local_server(port=0)  # opens your browser for sign-in
    TOKEN_FILE.write_text(creds.to_json())
    return creds


def _iter_parts(part: dict):
    """Emails are nested: walk every part, including parts inside parts."""
    yield part
    for sub in part.get("parts") or []:
        yield from _iter_parts(sub)


@dataclass
class FetchResult:
    attachments: list[EmailAttachment]
    skipped_messages: int   # emails skipped because they were already processed


def fetch_pdf_attachments(label: str = "Invoices", max_messages: int = 10,
                          skip_message_ids: set[str] | None = None) -> FetchResult:
    skip = skip_message_ids or set()
    if not label.strip():
        raise GmailError("A label is required. This app never reads your whole mailbox.")
    creds = _get_credentials()
    try:
        service = build("gmail", "v1", credentials=creds)
        listing = service.users().messages().list(
            userId="me",
            q=f"label:{label.strip().replace(' ', '-')} has:attachment filename:pdf",
            maxResults=max_messages,
        ).execute()

        found: list[EmailAttachment] = []
        skipped = 0
        for ref in listing.get("messages", []):
            if ref["id"] in skip:       # already processed: don't even download it
                skipped += 1
                continue
            msg = service.users().messages().get(
                userId="me", id=ref["id"], format="full"
            ).execute()

            for part in _iter_parts(msg.get("payload", {})):
                name = part.get("filename") or ""
                if not name.lower().endswith(".pdf"):
                    continue
                body = part.get("body", {})
                if body.get("size", 0) > MAX_PDF_BYTES:
                    continue

                if "data" in body:
                    raw = body["data"]
                elif "attachmentId" in body:
                    att = service.users().messages().attachments().get(
                        userId="me", messageId=ref["id"], id=body["attachmentId"]
                    ).execute()
                    raw = att["data"]
                else:
                    continue

                data = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4))
                found.append(EmailAttachment(f"{Path(name).stem}_{ref['id'][:6]}.pdf", data, ref["id"]))
        return FetchResult(found, skipped)
    except HttpError as e:
        raise GmailError(f"Gmail API error (status {e.resp.status}).") from e