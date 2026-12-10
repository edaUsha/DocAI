from src.gmail_source import GmailError, fetch_pdf_attachments

try:
    items = fetch_pdf_attachments("Invoices", max_messages=5)
except GmailError as e:
    print("ERROR:", e)
else:
    print(f"Found {len(items)} PDF attachment(s)")
    for a in items:
        print(f"  {a.filename}  ({len(a.data) / 1024:.0f} KB)")