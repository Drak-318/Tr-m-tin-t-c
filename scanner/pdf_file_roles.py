"""Conservative filename role hints: never treat a form as a main PDF proof."""
import re
import unicodedata
from urllib.parse import unquote, urlsplit


def is_supplement_pdf(url):
    """Recognize explicit separately labelled forms/appendices/partials only.

    A full instrument whose subject mentions forms is not excluded.
    """
    name=unquote(urlsplit(url).path.rsplit("/",1)[-1]).casefold().replace("đ","d")
    name="".join(c for c in unicodedata.normalize("NFD",name) if unicodedata.category(c)!="Mn")
    return bool(re.search(r"^(?:\d+(?:[._-]\d+)*[._ -]+)?(?:mau[._ -]*so[._ -]*\d+|phu[._ -]*luc|appendix|annex)(?:[._ -]|\d|$)",name)
                or re.search(r"[-_ ](?:pl\d*|phu[._ -]*luc(?:[._ -]*\d+)?|trang[._ -]*1|first[._ -]*page)(?:[-_.]signed)?\.pdf$",name))
