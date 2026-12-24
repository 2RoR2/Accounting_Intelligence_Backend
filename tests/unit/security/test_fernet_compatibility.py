"""Authenticator seeds are stored Fernet-encrypted: a cryptography upgrade must still read them."""

from cryptography.fernet import Fernet, MultiFernet

# Made-up key; the token was written by cryptography 46.0.7, the version before FIXES-17B.
KEY = b"Y29tcGF0LXRlc3Qta2V5LW5vdC1hLXNlY3JldC0wMDA="
TOKEN = b"gAAAAABlU_EA5-B1jXmvncYnhbt5JrvP-elZ5WWky96cqrSLk5sFHU9Uj0qt0gplOu2gmsNisZK-dcQhZilc60BwWVk0GHE-1Y3-TIyGnvT3AtiiufMz2fU="


def test_a_seed_written_by_the_previous_version_still_decrypts():
    assert Fernet(KEY).decrypt(TOKEN) == b"JBSWY3DPEHPK3PXP"
    assert MultiFernet([Fernet(Fernet.generate_key()), Fernet(KEY)]).decrypt(TOKEN) == b"JBSWY3DPEHPK3PXP"
