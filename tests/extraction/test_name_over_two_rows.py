"""A supplier's name printed over two rows is confirmed, only for two neighbouring rows of one column (FIXES-17B)."""
from services.extraction.lite.structure import SourceIndex


def row(order, text, left, top, width=300, height=20, page=1):
    return {"order": order, "text": text, "page": page, "engine_score": 1.0,
            "box_polygon_pixels": [[left, top], [left + width, top], [left + width, top + height], [left, top + height]]}


def index(*rows):
    return SourceIndex({"rows": list(rows), "pages": [{"page": 1, "size": {}}, {"page": 2, "size": {}}]},
                       [[item] for item in rows])


def found(*rows):
    return [item["order"] for item in index(*rows).find_name("Meranti Hardware Supplies Sdn Bhd")]


FIRST = row(0, "MERANTI HARDWARE", 40, 40)


def test_two_neighbouring_rows_of_one_column_confirm_the_name():
    assert found(FIRST, row(1, "SUPPLIES SDN BHD", 60, 64, width=260)) == [0, 1]
    assert index(FIRST, row(1, "SUPPLIES SDN BHD", 40, 64)).find_text("Meranti Hardware Supplies Sdn Bhd") == []


def test_rows_apart_in_another_column_or_on_another_page_do_not():
    assert found(FIRST, row(1, "SUPPLIES SDN BHD", 40, 120)) == []          # a line or more between them
    assert found(FIRST, row(1, "SUPPLIES SDN BHD", 500, 64)) == []          # another column
    assert found(FIRST, row(1, "SUPPLIES SDN BHD", 40, 64, page=2)) == []   # another page
    assert found(row(0, "SUPPLIES SDN BHD", 40, 40), row(1, "MERANTI HARDWARE", 40, 64)) == []  # the wrong order
    assert found(FIRST, row(1, "TRADING SDN BHD", 40, 64)) == []            # not the name
