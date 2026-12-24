# The tools that make the nightly copy (OPS-05): PostgreSQL's own client, and gpg to encrypt.
# The same image as the db service, so pg_dump always has the server's version; a test compares them.
FROM postgres:16-alpine@sha256:e7642ac3e515e24afb33f63eb6a21f3326e4c0ae6110129f5ef206ee48502c93

RUN apk add --no-cache bash gnupg tar \
    && adduser -D -u 10001 backup \
    && mkdir /backups \
    && chown backup /backups

# The API's user ID: it can read the documents, and the upload container can read what this one writes.
USER backup
ENTRYPOINT []
CMD ["bash", "/backup/make.sh"]
