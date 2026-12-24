"""Uploads the encrypted copies to an S3-compatible bucket (OPS-05). Runs in the backup-store container.

    store.py preflight   exit 0 when every setting is filled in; exit 3, naming what is missing, when not
    store.py store       upload everything in /backups, check each size in the bucket, then empty /backups

It uploads only files that gpg has encrypted, and their checksums. The bucket's own rule deletes old copies, so the key
needs no right to delete (docs/RUNBOOK.md, section 2); this only warns when copies older than 15 days are still there.
"""
import os
import sys
from datetime import UTC, datetime, timedelta
from pathlib import Path
from urllib.parse import urlsplit

FOLDER = Path('/backups')
NEEDED = ('BACKUP_GPG_KEY_BASE64', 'BACKUP_S3_URI', 'BACKUP_S3_ENDPOINT', 'AWS_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY')
SHOWN_AS = {'AWS_ACCESS_KEY_ID': 'BACKUP_S3_ACCESS_KEY_ID', 'AWS_SECRET_ACCESS_KEY': 'BACKUP_S3_SECRET_ACCESS_KEY'}


class BackupError(RuntimeError):
    pass


def missing(env) -> list[str]:
    return ['ACCORDAI_' + SHOWN_AS.get(name, name) for name in NEEDED if not (env.get(name) or '').strip()]


def target(env) -> tuple[str, str]:
    """(bucket, prefix ending in / or empty)."""
    uri = urlsplit(env['BACKUP_S3_URI'].strip())
    if uri.scheme != 's3' or not uri.netloc:
        raise BackupError('ACCORDAI_BACKUP_S3_URI must look like s3://bucket/folder')
    # BACKUP_S3_ALLOW_HTTP is not in compose.yaml: only the automatic test, with its own bucket, sets it.
    if urlsplit(env['BACKUP_S3_ENDPOINT'].strip()).scheme != 'https' and env.get('BACKUP_S3_ALLOW_HTTP') != 'test':
        raise BackupError('ACCORDAI_BACKUP_S3_ENDPOINT must start with https://')
    prefix = uri.path.strip('/')
    return uri.netloc, prefix + '/' if prefix else ''


def client(env):
    import boto3
    from botocore.config import Config
    return boto3.client('s3', endpoint_url=env['BACKUP_S3_ENDPOINT'].strip(),
                        region_name=(env.get('BACKUP_S3_REGION') or '').strip() or 'auto',
                        # S3-compatible stores do not all accept the newer default checksums (as in OPS-03).
                        config=Config(request_checksum_calculation='when_required',
                                      response_checksum_validation='when_required',
                                      retries={'max_attempts': 5, 'mode': 'standard'}))


def store(env, s3=None, folder: Path = FOLDER, now: datetime | None = None) -> list[str]:
    bucket, prefix = target(env)
    copies = sorted(folder.glob('accordai-*.tar.gpg'))
    if not copies:
        raise BackupError('There is nothing to store: the copy was not made.')
    s3 = s3 or client(env)
    names = []
    for copy in copies:
        for path in (copy, copy.with_name(copy.name + '.sha256')):
            s3.upload_file(str(path), bucket, prefix + path.name)
            if s3.head_object(Bucket=bucket, Key=prefix + path.name)['ContentLength'] != path.stat().st_size:
                raise BackupError(f'{path.name} has another size in the bucket.')
            names.append(path.name)
    for name in names:
        (folder / name).unlink()
    limit = (now or datetime.now(UTC)) - timedelta(days=15)
    pages = s3.get_paginator('list_objects_v2').paginate(Bucket=bucket, Prefix=prefix + 'accordai-')
    old = sum(row['LastModified'] < limit for page in pages for row in page.get('Contents', []))
    if old:
        print(f'WARNING: {old} files older than 15 days are still stored. Add the 14-day rule to the bucket.')
    return names


def main(action: str, env) -> int:
    absent = missing(env)
    if absent:
        print('The nightly copy is not set up, so none was made. Missing: ' + ', '.join(absent))
        return 3
    try:
        target(env)
        if action == 'store':
            print('Stored: ' + ', '.join(store(env)))
    except BackupError as error:
        print(f'BACKUP FAILED: {error}', file=sys.stderr)
        return 1
    except Exception as error:  # noqa: BLE001 - the text may hold the bucket's address, so only its kind is shown
        code = getattr(error, 'response', {}).get('Error', {}).get('Code', '')
        print(f'BACKUP FAILED: {type(error).__name__} {code}', file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    if sys.argv[1:] not in (['preflight'], ['store']):
        sys.exit('usage: store.py preflight|store')
    sys.exit(main(sys.argv[1], os.environ))
