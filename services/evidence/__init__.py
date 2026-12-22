"""Evidence packs: a fixed PDF page and Excel working paper a person can re-check without the app (EVD-01).

`pack.py` reads one database snapshot, builds both files and stores them; `page.py`, `workbook.py` and `marks.py` draw;
`templates/` holds what is specific to one kind of check. No AI model is called anywhere in this package.
"""


class PackError(Exception):
    """A pack that would not be faithful to the books, so it is not made."""


class PackRefusal(Exception):
    """A request that cannot be met: the HTTP status, the reason code and the words for the person who asked."""

    def __init__(self, status: int, code: str, message: str):
        super().__init__(message)
        self.status, self.code, self.message = status, code, message
