"""One OCR run against a running staging stack, with the API's memory measured (OPS-01).

Runs in the ``smoke`` service of deploy/compose.yaml, started by deploy/build-smoke.ps1 on its own throwaway stack. It
draws two synthetic invoices that hold no text (a PNG and a scanned PDF), uploads them through the HTTPS proxy as a
made-up accountant, waits until they are read, and checks that OCR read them and that the printed amounts came out.
A second made-up company must not be able to open the file.

The container shares the API container's process list, so memory is the proportional set size (PSS) of the API and its
OCR child, sampled from outside the API's own memory limit. Prints one JSON line; exit code 1 when a check fails.
"""
import http.client
import io
import json
import os
import socket
import ssl
import sys
import threading
import time
import uuid
from decimal import Decimal

PROXY_HOST = 'proxy'
SITE = os.getenv('SMOKE_SITE', 'localhost')
ORIGIN = os.environ['FRONTEND_ORIGINS'].split(',')[0].strip()
WAIT_SECONDS = int(os.getenv('SMOKE_WAIT_SECONDS', '240'))
STILL_READING = {'uploaded', 'queued', 'processing', 'extracted', 'validating'}


class SmokeError(RuntimeError):
    pass


# --------------------------------------------------------------------------- memory of the API's processes
def pss_mb() -> dict[int, float]:
    """PSS in MB by process ID, for every process here but this one."""
    found = {}
    for name in os.listdir('/proc'):
        if not name.isdigit() or int(name) == os.getpid():
            continue
        try:
            with open(f'/proc/{name}/smaps_rollup', encoding='ascii') as handle:
                kilobytes = next(int(line.split()[1]) for line in handle if line.startswith('Pss:'))
        except (OSError, StopIteration):   # the process ended, or is the pause process of another user
            continue
        found[int(name)] = kilobytes / 1024
    return found


class Sampler(threading.Thread):
    def __init__(self):
        super().__init__(daemon=True)
        self.peak, self.processes, self.samples, self.done = 0.0, 0, 0, threading.Event()

    def run(self):
        while not self.done.wait(0.1):
            now = pss_mb()
            self.samples += 1
            self.peak = max(self.peak, sum(now.values()))
            self.processes = max(self.processes, len(now))


# --------------------------------------------------------------------------- the invoices
def invoice(number: str, subtotal: Decimal, tax: Decimal):
    """A page as a picture: nothing on it can be read without OCR. The reader calls a page an invoice only when it
    finds a title and an item table, so both are drawn."""
    from PIL import Image, ImageDraw, ImageFont

    page = Image.new('RGB', (1240, 1754), 'white')
    draw = ImageDraw.Draw(page)

    def write(x, y, text, size=30):
        draw.text((x, y), text, fill='black', font=ImageFont.load_default(size=size))

    write(90, 90, 'Contoh Bekalan Sdn Bhd', 46)
    write(90, 160, 'SYNTHETIC SAMPLE - NOT A REAL INVOICE')
    write(90, 280, 'INVOICE', 54)
    write(90, 380, f'Invoice No: {number}')
    write(90, 430, 'Invoice Date: 12/11/2026')
    write(90, 480, 'Bill To: Ujian Staging Sdn Bhd')
    write(90, 530, 'Currency: MYR')
    write(90, 620, 'Description')
    write(560, 620, 'Qty')
    write(700, 620, 'Price')
    write(900, 620, 'Amount')
    draw.line((90, 670, 1150, 670), fill='black', width=3)
    write(90, 700, 'Office paper A4')
    write(560, 700, '1')
    write(700, 700, f'{subtotal:,.2f}')
    write(900, 700, f'{subtotal:,.2f}')
    draw.line((90, 760, 1150, 760), fill='black', width=3)
    for row, (label, amount) in enumerate((('Subtotal', subtotal), ('SST 8%', tax), ('Total', subtotal + tax))):
        write(600, 800 + 60 * row, label)
        write(900, 800 + 60 * row, f'{amount:,.2f}')
    return page


def file_bytes(page, file_format: str) -> bytes:
    buffer = io.BytesIO()
    page.save(buffer, file_format, **({'resolution': 150} if file_format == 'PDF' else {}))
    return buffer.getvalue()


# --------------------------------------------------------------------------- made-up people, and requests
def accountant(run: str, name: str) -> str:
    """A new made-up company with one accountant; returns a session cookie. No password and no email."""
    from database.connection import connect
    from main import ACCESS, issue_session
    from security.authentication import create_access_token

    address = f'{name}-{run}@smoke.test'
    with connect() as db:
        tenant = db.execute("""INSERT INTO tenants(tenant_code,name,registration_number,admin_email,seat_limit)
            VALUES (%s,%s,%s,%s,5) RETURNING id""",
                            (f'SMOKE-{name}-{run}'.upper(), f'Smoke {name} {run}', f'SMOKE-{name}-{run}', address)).fetchone()
        user = db.execute("""INSERT INTO users(tenant_id,name,email,role,status)
            VALUES (%s,%s,%s,'accountant','active') RETURNING *""", (tenant['id'], f'Smoke {name}', address)).fetchone()
        session_id, _refresh, _expires = issue_session(db, user)
    return f'{ACCESS}={create_access_token(str(user["id"]), session_id)}'


def request(method: str, path: str, cookie: str, body: bytes = b'', content_type: str | None = None):
    """(status, body) through the proxy. The certificate is Caddy's own and the two containers share a private
    network, so it is not verified here."""
    context = ssl.create_default_context()
    context.check_hostname = False
    context.verify_mode = ssl.CERT_NONE
    connection = http.client.HTTPSConnection(SITE, timeout=60)
    connection.sock = context.wrap_socket(socket.create_connection((PROXY_HOST, 443), timeout=60), server_hostname=SITE)
    headers = {'Cookie': cookie, 'X-Requested-With': 'AccountingIntelligence', 'Origin': ORIGIN}
    if content_type:
        headers['Content-Type'] = content_type
    try:
        connection.request(method, path, body or None, headers)
        answer = connection.getresponse()
        return answer.status, answer.read()
    finally:
        connection.close()


def upload(cookie: str, filename: str, mime: str, data: bytes) -> str:
    boundary = uuid.uuid4().hex
    body = (f'--{boundary}\r\nContent-Disposition: form-data; name="file"; filename="{filename}"\r\n'
            f'Content-Type: {mime}\r\n\r\n').encode() + data + f'\r\n--{boundary}--\r\n'.encode()
    status, answer = request('POST', '/api/documents?kind=invoice', cookie, body,
                             f'multipart/form-data; boundary={boundary}')
    if status != 201:
        raise SmokeError(f'Upload of {filename} answered {status}: {answer[:300]!r}')
    return json.loads(answer)['id']


def wait_until_read(document_id: str) -> str:
    from database.connection import connect

    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        with connect() as db:
            row = db.execute('SELECT status::text AS status FROM documents WHERE id=%s', (document_id,)).fetchone()
        if row['status'] not in STILL_READING:
            return row['status']
        time.sleep(0.5)
    raise SmokeError(f'Not read after {WAIT_SECONDS} s.')


def check_reading(cookie: str, document_id: str, number: str, total: Decimal) -> list[str]:
    status, answer = request('GET', f'/api/documents/{document_id}/extraction', cookie)
    if status != 200:
        raise SmokeError(f'The reading answered {status}.')
    raw = json.loads(answer)['raw']
    read_from = [page['read_from'] for page in (raw.get('provenance') or {}).get('pages') or []]
    if read_from != ['ocr']:
        raise SmokeError(f'Expected one page read by OCR, found {read_from}.')
    text = json.dumps(raw.get('fields')).replace(',', '')
    for expected in (number, f'{total:.2f}'):
        if expected not in text:
            raise SmokeError(f'{expected} is not among the fields that were read.')
    return read_from


def main() -> dict:
    run = uuid.uuid4().hex[:8]
    cookie, stranger = accountant(run, 'one'), accountant(run, 'two')
    status, _ = request('GET', '/api/ready', cookie)
    if status != 200:
        raise SmokeError(f'/api/ready answered {status}.')
    idle = sum(pss_mb().values())
    if not idle:
        raise SmokeError('The API processes cannot be seen, so memory cannot be measured.')
    documents = []
    for index, (file_format, extension, mime) in enumerate((('PNG', 'png', 'image/png'),
                                                            ('PDF', 'pdf', 'application/pdf'))):
        number, subtotal = f'INV-2026-{4101 + index}', Decimal('1250.00') + 100 * index
        tax = (subtotal * Decimal('0.08')).quantize(Decimal('0.01'))
        # The run ID in a corner makes every file new, because the API refuses a second copy.
        page = invoice(number, subtotal, tax)
        data = file_bytes(page, file_format) + (f'\n%{run}\n'.encode() if file_format == 'PDF' else b'')
        sampler = Sampler()
        sampler.start()
        started = time.monotonic()
        document_id = upload(cookie, f'smoke-{run}-{index}.{extension}', mime, data)
        state = wait_until_read(document_id)
        seconds = round(time.monotonic() - started, 1)
        sampler.done.set()
        sampler.join()
        read_from = check_reading(cookie, document_id, number, subtotal + tax)
        time.sleep(3)
        documents.append({'format': file_format, 'status': state, 'read_from': read_from, 'seconds': seconds,
                          'total_read': f'{subtotal + tax:.2f}', 'peak_mb': round(sampler.peak, 1),
                          'after_mb': round(sum(pss_mb().values()), 1), 'processes': sampler.processes,
                          'samples': sampler.samples})
        path = f'/api/documents/{document_id}/file'
        own, other = request('GET', path, cookie)[0], request('GET', path, stranger)[0]
        if own != 200 or other != 404:
            raise SmokeError(f'The file answered {own} to its owner and {other} to another company (expected 200, 404).')
    return {'ok': True, 'idle_mb': round(idle, 1), 'peak_mb': max(d['peak_mb'] for d in documents),
            'documents': documents}


if __name__ == '__main__':
    sys.path.insert(0, '/app')
    try:
        result = main()
    except SmokeError as error:
        result = {'ok': False, 'error': str(error)}
    print('SMOKE ' + json.dumps(result), flush=True)
    sys.exit(0 if result['ok'] else 1)
