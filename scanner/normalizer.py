import re
import unicodedata
from html import unescape
from datetime import datetime
from zoneinfo import ZoneInfo
from urllib.parse import urlsplit, urlunsplit, parse_qsl, urlencode, unquote
from .date_verifier import parse_date, extract_issue_date, resolve_document_date, has_document_date
from .classification import classify_document as _classify_document, _is_draft_title
from .deduplication import CENTRAL_REFERENCE_REGEX, document_identity, is_sbv_return_link, danang_detail_key

DOC_REGEX = re.compile(
    r"\b(Nghị quyết liên tịch|Văn bản hợp nhất|Pháp lệnh|Nghị định|Thông tư|"
    r"Quyết định|Nghị quyết|Chỉ thị|Công văn|Kết luận|Thông báo|Công điện|"
    r"Kế hoạch|Báo cáo|Hướng dẫn|Giấy mời|Luật|Lệnh)\s+(?:số\s*)?"
    r"([0-9]{1,7}(?:/[0-9]{4})?(?:/[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*/[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*))",
    re.I
)
FALLBACK_TYPES = ["Nghị quyết liên tịch","Văn bản hợp nhất","Công điện","Nghị định","Thông tư","Quyết định","Nghị quyết","Chỉ thị","Công văn","Kết luận","Hướng dẫn","Kế hoạch","Thông báo","Quy chế","Quy định","Chương trình","Giấy mời","Dự thảo","Luật"]
JUNK_EXACT = ["phổ biến giáo dục pháp luật","tuyên truyền phổ biến pháp luật","xây dựng, phổ biến chính sách, pháp luật","trang chủ","liên hệ","giới thiệu","sơ đồ cổng thông tin","đăng nhập","đăng ký"]
CENTRAL_SIGNALS = ["nđ-cp","nq-cp","qđ-ttg","ct-ttg","vbhn-","/tw","-tw","qh15","qh16","ubtvqh","tt-b","tt-nhnn","tt-ktnn","tt-ttcp","tt-vpcp","qđ-b","qđ-nhnn","chính phủ","thủ tướng","quốc hội","bộ ","ngân hàng nhà nước","kiểm toán nhà nước"]
LOCAL_KEYWORDS = ["ubnd","ủy ban nhân dân","hđnd","hội đồng nhân dân","qđ-ubnd","nq-hđnd","ct-ubnd","kh-ubnd","tỉnh ","thành phố ","sở "]

# Local documents are retained only when they concern a policy or issue with
# broad public relevance. These are deliberately topic-based, not document-type
# based: a local resolution or decision can still be important.
LOCAL_RELEVANCE_TOPICS = (
    # Giáo dục, đào tạo
    "giáo dục", "đào tạo", "tuyển sinh", "học phí", "giáo viên", "nhà giáo",
    "học sinh", "sinh viên", "trường học", "cơ sở giáo dục", "chương trình giáo dục",
    # Cán bộ, công chức, viên chức và chế độ tiền lương
    "cán bộ", "công chức", "viên chức", "cán bộ công chức", "cán bộ, công chức",
    "vị trí việc làm", "biên chế", "tuyển dụng công chức", "tuyển dụng viên chức",
    "bổ nhiệm công chức", "bổ nhiệm viên chức", "ngạch công chức", "chức danh nghề nghiệp",
    "tiền lương", "xếp lương", "bảng lương", "phụ cấp", "chế độ đãi ngộ",
    "nâng bậc lương", "nâng lương", "mức lương cơ sở",
    # Y tế
    "y tế", "khám chữa bệnh", "khám bệnh", "chữa bệnh", "bảo hiểm y tế",
    "viện phí", "giá dịch vụ y tế", "dược", "cơ sở khám bệnh",
    # Thuế, hải quan, hóa đơn và chứng từ
    "thuế", "hải quan", "hóa đơn", "hoá đơn", "chứng từ", "kê khai thuế",
    "quản lý thuế", "lệ phí trước bạ", 
    # Lao động và an sinh liên quan trực tiếp
    "lao động", "người lao động", "hợp đồng lao động", "tiền công",
    "bảo hiểm xã hội", "trợ cấp thất nghiệp", "an toàn lao động",
    # Đất đai, nhà ở và quy hoạch
    "đất đai", "quyền sử dụng đất", "sử dụng đất", "giao đất", "thuê đất", "tiền thuê đất", "thu hồi đất", "bồi thường về đất", "bồi thường khi Nhà nước thu hồi đất", "giải phóng mặt bằng", "tái định cư", "bảng giá đất",
    "giá đất", "quy hoạch sử dụng đất", "kế hoạch sử dụng đất",
    "đấu giá quyền sử dụng đất", "nhà ở xã hội", "nhà ở", "quy hoạch xây dựng",
    "quy hoạch đô thị", "quy hoạch tỉnh", "quy hoạch phân khu",
    "quy hoạch chung đô thị", "quy hoạch chung xã",
    "chăm sóc sức khỏe phụ nữ và trẻ em bị bạo lực",
    # Other public policy fields requested for provincial coverage. Use
    # specific phrases (not a bare "phí", "đất" or "hỗ trợ").
    "phòng cháy", "chữa cháy", "cứu nạn cứu hộ", "cứu nạn, cứu hộ",
    "an toàn giao thông", "trật tự an toàn giao thông", "giao thông đường bộ",
    "đăng kiểm", "quản lý vận tải", "đăng ký xe",
    "thủ tục hành chính hàng hải", "đường thủy nội địa",
    "mức thu phí", "thu phí", "lệ phí", "miễn, giảm phí", "phí sử dụng",
    "an sinh xã hội", "chính sách hỗ trợ", "trợ giúp xã hội", "định mức hỗ trợ",
    "quản lý nhà nước trong lĩnh vực xây dựng", "quản lý vật liệu xây dựng",
    "quy định về đấu thầu", "quy định lựa chọn nhà thầu", "quy trình lựa chọn nhà thầu",
    "đơn giá nhân công xây dựng", "đình chỉ lưu hành và thu hồi sản phẩm mỹ phẩm",
)

PERSONAL_OR_ONE_OFF_PATTERNS = (
    r"\bthu hồi đất\b.{0,180}\b(?:ông|bà|hộ gia đình|cá nhân|tổ chức)\b",
    r"\b(?:giao đất|cho thuê đất)\b.{0,180}\b(?:ông|bà|hộ gia đình|cá nhân)\b",
    r"\b(?:thửa đất số|tờ bản đồ số)\b",
)

def is_local_scope(group="", agency="", source_url=""):
    """Infer local scope from source metadata as well as its configured group.

    Some local portals were accidentally labelled 'Văn Bản TW' in the CSV;
    the issuing/source agency name therefore acts as a second signal.
    """
    g = clean_title(group).casefold()
    a = clean_title(agency).casefold()
    if g in {"địa phương", "văn bản địa phương", "công an"}:
        return True
    if re.search(r"^(?:ubnd|ủy ban nhân dân|chủ tịch (?:ubnd|ủy ban nhân dân)|hđnd|hội đồng nhân dân|sở\s|văn phòng ubnd|đảng bộ tỉnh)", a):
        return True
    if a.startswith("công an "):
        return True
    if any(x in a for x in ("tỉnh ", "thành phố ", "tp. ", "quận ", "huyện ", "thị xã ", "xã ", "phường ")):
        return True
    if a.startswith(("đà nẵng ", "hải phòng ", "tp.hcm", "tp. hồ chí minh", "huế -", "thanh khê ")):
        return True
    return False

def _person_name_in_parentheses(title):
    """A conservative name cue, only for individual personnel decisions."""
    surnames={"nguyễn","trần","lê","phạm","hoàng","huỳnh","phan","vũ","võ",
              "đặng","bùi","đỗ","ngô","hồ","dương","đinh","lý","trương","mai",
              "tạ","chu","cao","lưu","đoàn","trịnh","vương","hà","tô","phùng"}
    for part in re.findall(r"\(([^()]{3,90})\)",clean_title(title)):
        # A job title or organizational abbreviation is not a person's name.
        name=part.split(",",1)[0].strip()
        words=name.split()
        if (2<=len(words)<=6 and words[0].casefold() in surnames
                and all(re.fullmatch(r"[^\W\d_]+",w,re.UNICODE)
                        and w[0].isupper() and w[1:].islower() for w in words)):
            return True
    return False


def is_personal_or_one_off_document(title, doc_type="", doc_number=""):
    """Reject individual administrative outcomes, not generally applicable rules."""
    text = clean_title(f"{title} {doc_type} {doc_number}").casefold()
    kind = clean_title(doc_type).casefold()
    is_decision = kind == "quyết định"

    award_action = re.search(r"\b(?:khen thưởng|truy tặng|tặng bằng khen)\b", text, re.I)
    award_recipient = re.search(r"\b(?:cho ông|cho bà|cho cá nhân|các cá nhân|tập thể|đơn vị)\b", text, re.I)
    if award_action and (is_decision or award_recipient):
        return True

    # A decision imposing a fine on one case is excluded. General decrees or
    # circulars that regulate sanctioning regimes remain in the collection.
    if is_decision and re.search(r"\b(?:xử phạt|phạt tiền)\b", text, re.I):
        return True

    # Explicit administrative outcomes override broad topic keywords such as land.
    # General rules about these procedures are not outcomes.
    general_rule = bool(re.search(r"\b(?:quy định|quy chế|quy trình|trình tự|thủ tục|chính sách|tiêu chí|định mức|mức thu)\b", text))
    headline = clean_title(title).casefold()
    # A cited resolution does not turn a meeting notice into its original.
    if re.match(r"^họp về kết quả triển khai thực hiện chính sách theo nghị quyết số\b",headline):
        return True
    if not general_rule:
        if re.search(r"\bchấm dứt hiệu lực của quyết định khoanh tiền thuế nợ đối với "
                     r"(?:công ty|doanh nghiệp|hộ kinh doanh|chi nhánh|ông|bà|hợp tác xã)\b",headline):
            return True
        if re.match(r"^(?:tb|thông báo)\s+(?:số\s*)?\d+/tb-tcs\d+\s+về việc người nộp thuế chuyển cơ quan thuế quản lý\s+\S",headline):
            return True
        if re.match(r"^quyết định công nhận danh hiệu [“\"']?lao động tiên tiến\b",headline):
            return True
        if re.match(r"^(?:thông báo|kế hoạch tổ chức) sinh hoạt chuyên đề\b",headline):
            return True
    # Salary adjustments and personnel transfers for one named employee are
    # implementation decisions, not generally applicable salary policy.
    personnel_action=r"(?:nâng\s+(?:bậc\s+)?lương|xếp\s+lương|bổ nhiệm(?: lại)?|điều động|luân chuyển|miễn nhiệm|tiếp nhận)"
    if is_decision and not general_rule and re.search(r"\b"+personnel_action+r"\b",text):
        explicit_person=bool(re.search(r"\b(?:đối với|cho)\s+(?:ông|bà|đồng chí)\s+[^\W\d_]+",text)
                             or re.search(r"\((?:ông|bà|đồng chí)\s+[^\W\d_]+",text)
                             or _person_name_in_parentheses(title))
        if explicit_person:
            return True
        if re.match(r"^(?:(?:quyết định)(?:\s+(?:số\s*)?\d[^\s]*)?\s+)?(?:về việc\s+|v/v\s*)?"
                    r"(?:luân chuyển|điều động|bổ nhiệm(?: lại)?|miễn nhiệm|tiếp nhận)\s+đối với\s+viên chức quản lý(?:\s+(?:chủ tịch|ủy ban nhân dân)\b|\s*$)",clean_title(title).casefold()):
            return True
    # One named registration center's acting-director appointment is a
    # personnel outcome, even when the individual name is absent from the
    # headline. Do not generalize to delegation powers or staffing policies.
    if is_decision and not general_rule and re.match(
        r"^(?:(?:quyết định)(?:\s+(?:số\s*)?\d[^\s]*)?\s+)?(?:về việc\s+|v/v\s*)?"
        r"giao quyền\s+giám đốc\s+trung tâm đăng kiểm\s+\d{2}\.\d{2}\.[a-z](?!\w)",
        clean_title(title).casefold()):
        return True
    if kind=="thông báo" and not general_rule and re.match(
        r"^(?:thông báo\s+)?(?:về\s+)?trường hợp (?:không )?đủ điều kiện nâng\s+(?:bậc\s+)?lương\b",
        clean_title(title).casefold()):
        return True
    if re.search(r"\b(?:thông báo\s+)?kết quả\s+(?:đăng ký đất đai|đăng ký biến động đất đai|cấp giấy chứng nhận|đấu giá|đấu thầu|lựa chọn nhà thầu|tuyển dụng|thi tuyển|xét tuyển)\b", text) and not general_rule:
        return True
    if re.search(r"\b(?:bổ nhiệm(?: lại)?|điều động|luân chuyển|miễn nhiệm|tiếp nhận)\s+(?:ông|bà|đồng chí)\b", text) and not general_rule:
        return True
    # A named person in an explicit disposition of an individual complaint
    # is not a rule governing complaints or a general administrative procedure.
    if (is_decision and not general_rule and re.fullmatch(r"\d{1,7}/QĐ-UBND",normalize_document_number(doc_number))
            and re.match(r"^(?:quyết định(?:\s+(?:số\s*)?\d[^\s]*)?\s+)?(?:về việc\s+)?đình chỉ giải quyết khiếu nại\s+",clean_title(title),re.I)):
        if (re.search(r"\(vụ việc\s+",clean_title(title),re.I)
                and _person_name_in_parentheses(re.sub(r"\(vụ việc\s+","(",clean_title(title),flags=re.I))):
            return True
        person=re.search(r"(?i:đình chỉ giải quyết khiếu nại\s+của\s+(?:ông|bà)\s+)([^,;()]{3,90})[.]?$",clean_title(title))
        if person:
            words=person[1].strip(" .").split()
            if (2<=len(words)<=6 and all(re.fullmatch(r"[^\W\d_]+",w,re.UNICODE) and w[0].isupper() and w[1:].islower() for w in words)):
                return True
    if re.search(r"\b(?:giao đất|cho thuê đất|thu hồi đất|chuyển mục đích sử dụng đất)\b.{0,180}\b(?:công ty|doanh nghiệp|hợp tác xã|tập đoàn|ban quản lý dự án|ông|bà|hộ gia đình)\b", text) and not general_rule:
        return True
    if re.search(r"\bcho\s+(?:công ty|doanh nghiệp|hợp tác xã|tập đoàn)\b.{0,140}\bthuê đất\b", text) and not general_rule:
        return True
    if re.search(r"\b(?:thông báo|thông tin)\b.{0,100}\bcho thuê\s+(?:nhà|đất)\b.{0,100}\b(?:cơ sở|trụ sở|địa chỉ|thửa đất)\b", text) and not general_rule:
        return True

    # A single recipient's emergency social-care placement request is a
    # case outcome, not a social-assistance policy. Match the explicit own
    # Tờ trình family, exact action, and capitalized name cue; do not infer a
    # case from the words "bảo vệ khẩn cấp" or "trợ giúp xã hội" alone.
    if (kind == "tờ trình" and not general_rule
            and re.fullmatch(r"\d{1,7}/TTR-UBND", normalize_document_number(doc_number))):
        subject = clean_title(title)
        recipient = re.match(
            r"(?i:^(?:tờ trình(?:\s+(?:số\s*)?\d[^\s]*)?\s+)?"
            r"(?:về việc\s+|v\s*/\s*v\s*[:.]?\s*)?"
            r"đề nghị tiếp nhận đối tượng cần bảo vệ khẩn cấp vào cơ sở trợ giúp xã hội"
            r"\s+(?:đối với|cho)\s+(?:em|cháu|ông|bà)\s+)"
            r"([^\W\d_]+)\s+([^\W\d_]+)\b", subject)
        if recipient and all(word[0].isupper() for word in recipient.groups()):
            return True

    # Clinical practice identity checks and one named clinic's technical
    # approval are individual implementation outcomes, not health policy.
    # Require the observed issuing-number family and an explicit recipient.
    # An opaque verification heading alone does not establish one-person scope.
    health_heading = clean_title(title).casefold()
    health_heading = re.sub(
        r"^(?:công văn|quyết định)(?:\s+(?:số\s*)?\d[^\s]*)?\s+", "", health_heading)
    health_heading = re.sub(r"^(?:về việc\s+|v\s*/\s*v\s*[:.]?\s*)", "", health_heading)
    health_number = normalize_document_number(doc_number)
    if not general_rule:
        if (kind == "công văn" and re.fullmatch(r"\d{1,7}/SYT-NVY", health_number)
                and re.match(r"^xác minh thông tin hành nghề khám bệnh\s*,?\s+chữa bệnh\s+"
                             r"(?:của\s+)?(?:ông|bà)\s+[^\W\d_]+\s+[^\W\d_]+\b",
                             health_heading)):
            return True
        if (is_decision and re.fullmatch(r"\d{1,7}/QĐ-SYT", health_number)
                and re.match(r"^phê duyệt danh mục kỹ thuật cho phép thực hiện tại\s+"
                             r"phòng khám đa khoa\s+[^\W\d_][^\n]{1,150}\s+thuộc\s+"
                             r"công ty\s+[^\W\d_]+", health_heading)):
            return True

    # The actual 5876/QĐ-UBND Lâm Đồng is a certificate-revocation
    # decision whose Gazette heading omits the recipient's name. Only the
    # complete standalone operative legal-practice credential heading is
    # sufficient; keep regulations/procedures, even if they mention revocation.
    if (is_decision and not general_rule
            and re.fullmatch(r"\d{1,7}/QĐ-UBND",normalize_document_number(doc_number))
            and re.fullmatch(r"(?:quyết định(?:\s+(?:số\s*)?\d{1,7}/qđ-ubnd)?\s+)?"
                             r"(?:về việc\s+|v\s*/\s*v\s*[:.]?\s*)?"
                             r"thu hồi chứng chỉ hành nghề luật sư[.!]?",clean_title(title).casefold())):
        return True

    # Individual certificates/appointments are case outcomes, not public policy.
    if is_decision and re.search(
        r"\b(?:bổ nhiệm|điều động|luân chuyển|miễn nhiệm|tiếp nhận)\b.{0,100}\b(?:ông|bà|cá nhân)\b",
        text, re.I
    ):
        return True
    if is_decision and re.search(
        r"\b(?:cấp|cấp lại|thu hồi)\b.{0,100}\b(?:chứng chỉ|bằng(?: tốt nghiệp)?|giấy chứng nhận|giấy phép hành nghề)\b.{0,80}\b(?:cho ông|cho bà|cá nhân|hộ gia đình)\b",
        text, re.I
    ):
        return True

    # A specific land valuation approval for one named development is an
    # implementation outcome, not a province-wide land price policy.
    if is_decision and not general_rule and re.match(
        r"^(?:(?:quyết định)(?:\s+(?:số\s*)?\d[^\s]*)?\s+)?(?:về việc\s+)?phê duyệt giá đất cụ thể\b",
        clean_title(title).casefold()) and re.search(
        r"\bđối với dự án\s+(?:khu\s+du lịch|khu\s+đô thị|khu\s+dân cư)\s+[^\W\d_]+",text):
        return True


    # Gazette 5799/QĐ-UBND uses "tính tiền ... để thực hiện dự án"
    # instead of "đối với dự án". Require the own local decision number,
    # the actual conversion-charge action and a named development/locality.
    if (is_decision and not general_rule
            and re.fullmatch(r"\d{1,7}/QĐ-UBND",normalize_document_number(doc_number))
            and re.match(r"^(?:quyết định(?:\s+(?:số\s*)?\d[^\s]*)?\s+)?(?:về việc\s+)?"
                         r"phê duyệt giá đất cụ thể tính tiền chuyển mục đích sử dụng "
                         r"(?:đất\s+)?từ đất [^.;]{1,100} sang đất [^.;]{1,100} để thực hiện dự án "
                         r"khu dân cư\s+[^.;]{2,160}\s+tại\s+(?:xã|phường)\s+[^.;]{2,100}[.]?$",
                         clean_title(title).casefold())):
        return True

    # The official local headline can omit the decision number. Only an
    # operative grant to one named pagoda at a named commune/ward is a case
    # disposition; never exclude religious land policies or a class of sites.
    if is_decision and not general_rule:
        grant=re.fullmatch(
            r"(?i:(?:quyết định(?:\s+(?:số\s*)?\d[^\s]*)?\s+)?(?:về việc\s+)?giao đất cho chùa\s+)"
            r"([^,;()]{3,100})(?i:\s+tại\s+(?:xã|phường)\s+)"
            r"([^,;()]{2,100}?)(?:\s*,?\s+(?i:tỉnh|thành phố)\s+[^;()]{2,100})?[.]?",clean_title(title))
        if grant:
            name=grant[1].strip().split()
            place=grant[2].strip().split()
            if (2<=len(name)<=8 and all(w.isalpha() and w[0].isupper() for w in name)
                    and 1<=len(place)<=6 and all(w.isalpha() and w[0].isupper() for w in place)):
                return True

    # Operational individual investment/licence/land decisions and one-off
    # annual department payments, rather than public regulatory policies.
    heading=clean_title(title).casefold()
    heading=re.sub(r"^quyết định(?:\s+(?:số\s*)?\d[^\s]*)?\s+","",heading)
    heading=re.sub(r"^về việc\s+","",heading)
    if is_decision and not general_rule:
        own=normalize_document_number(doc_number)
        if (own.endswith("/QĐ-BCT") and re.fullmatch(
                r"thu hồi giấy xác nhận đủ điều kiện làm thương nhân phân phối xăng dầu[.]?",heading)):
            return True
        # Individual education-property transfers to identified commune/ward
        # recipients are operational case decisions, not general land or
        # education policy. Match the non-year decision family, own action,
        # named locality, education assets and management/use outcome.
        # General regulations and province-wide plans remain eligible.
        if (re.fullmatch(r"\d{1,7}/QĐ-UBND",own)
                and re.match(r"^(?:giao tài sản công|điều chuyển(?: và chuyển đổi công năng sử dụng)? tài sản(?: công)?)\b",heading)
                and re.search(r"\b(?:đơn vị sự nghiệp giáo dục|cơ sở giáo dục công lập|sự nghiệp giáo dục)\b",heading)
                and re.search(r"\bquản lý(?:\s+quản lý)?\s*,\s*sử dụng\b",heading)
                and re.search(r"(?i:\btrên địa bàn\s+(?:xã|phường)\s+)"
                              r"[A-ZÀ-ỸĐ][^\W\d_]+(?:\s+[A-ZÀ-ỸĐ][^\W\d_]+){1,4}\b",
                              clean_title(title))):
            return True
        # Individual land-use progress extension (actual municipal case), not
        # a generally applicable rule or a grant to companies as a class.
        if (own.endswith("/QĐ-UBND") and re.fullmatch(
                r"gia hạn tiến độ sử dụng đất cho công ty (?:cổ phần|trách nhiệm hữu hạn|tnhh)\s+"
                r"[^\W\d_].{2,180}\s+do không đưa đất vào sử dụng trong thời hạn "
                r"\d{1,2} tháng liên tục kể từ khi nhận bàn giao đất trên thực địa[.]?",heading)):
            return True
        # News counterpart of the same case-specific decision: a fixed term
        # for one named corporate recipient, not a class of enterprises.
        if own.endswith("/QĐ-UBND"):
            raw=clean_title(title)
            raw=re.sub(r"^quyết định(?:\s+(?:số\s*)?\d[^\s]*)?\s+","",raw,flags=re.I)
            raw=re.sub(r"^về việc\s+","",raw,flags=re.I)
            extension=re.fullmatch(r"gia hạn [1-9]\d{0,2} tháng tiến độ sử dụng đất đối với công ty "
                                    r"(?:cổ phần|trách nhiệm hữu hạn|tnhh)\s+(.{4,180})[.]?",raw,re.I)
            if extension:
                name=extension[1].rstrip(".").strip()
                parts=name.split()
                if (len(parts)>=2 and all(word[0].isupper() and word.isalpha() for word in parts[-2:])
                        and not re.search(r"\b(?:có trụ sở|hoạt động trong|thuộc đối tượng|được giao|trên địa bàn|các doanh nghiệp)\b",name,re.I)):
                    return True
        if (own.endswith("/QĐ-UBND") and re.fullmatch(
                r"chấp thuận chủ trương đầu tư đồng thời chấp thuận nhà đầu tư[.]?",heading)):
            return True
        if (own.endswith("/QĐ-STP") and re.fullmatch(
                r"hỗ trợ tiền thưởng năm 20\d{2} cho hợp đồng lao động(?:\s+giám đốc sở tư pháp tỉnh .+)?[.]?",heading)):
            return True
        if re.match(r"^giao đất cho trường (?:mầm non|tiểu học|trung học cơ sở|trung học phổ thông)\s+[^\W\d_]",heading) and re.search(
                r"\bđể thực hiện dự án\b",heading):
            return True

    # Vehicle plate-specific permit revocations are case outcomes, not
    # general transport regulation. Require an actual registration identifier
    # rather than matching every title about transport permits.
    if is_decision and not general_rule and re.search(
        r"\bthu hồi\s+phù hiệu\s+xe\s+ô tô\b",text
    ) and re.search(r"(?<!\w)\d{2}[a-z]{1,2}(?:[-.\s]*\d){5}(?!\w)",text,re.I):
        return True

    permit_action = re.search(
        r"\b(?:cấp|cấp lại|gia hạn|điều chỉnh|thu hồi|hủy bỏ)\b.{0,100}"
        r"\b(?:giấy phép|giấy chứng nhận|chứng chỉ hành nghề)\b",
        text, re.I
    )
    named_recipient = re.search(
        r"\b(?:cho|đối với|của)\s+(?:ông|bà|cá nhân|hộ gia đình|công ty|doanh nghiệp|tổ chức|"
        r"trung tâm|bệnh viện|trường|hợp tác xã)\b",
        text, re.I
    )
    general_licensing_rule = re.search(
        r"\b(?:quy định|hướng dẫn|trình tự|thủ tục)\b.{0,100}\b(?:việc\s+)?"
        r"(?:cấp|điều chỉnh|thu hồi|gia hạn)\b",
        text, re.I
    )
    if permit_action and named_recipient and not general_licensing_rule:
        return True

    return any(re.search(pattern, text, re.I) for pattern in PERSONAL_OR_ONE_OFF_PATTERNS)

def local_organizer_decision(number,agency):
    """An explicitly identified local committee is not a central BTC issuer."""
    return bool(re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?QĐ-BTC",normalize_document_number(number))
                and re.fullmatch(r"Ban Tổ chức .+ \(UBND (?:tỉnh|thành phố) [^()]+\)",clean_title(agency),re.I))



def is_relevant_local_document(title, doc_type="", doc_number=""):
    """Keep local instruments only for the user's selected public-interest fields.

    Match complete phrases rather than arbitrary substrings: generic wording
    such as "đất trên tuyến đường" must not make a flood-response dispatch a
    land-policy document.
    """
    text = clean_title(f"{title} {doc_type} {doc_number}").casefold()
    if is_personal_or_one_off_document(title, doc_type, doc_number):
        return False
    for topic in LOCAL_RELEVANCE_TOPICS:
        phrase = re.escape(topic.casefold())
        if re.search(r"(?<![0-9a-zà-ỹ])" + phrase + r"(?![0-9a-zà-ỹ])", text):
            return True
    return False


def canonicalize_url(url):
    try:
        p=urlsplit(str(url).strip())
        q=[(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True) if not is_sbv_return_link(p,k,v) and not k.lower().startswith("utm_") and k.lower() not in {"_gl","_ga","fbclid","gclid","ref","source"}]
        return urlunsplit((p.scheme.lower(),p.netloc.lower(),p.path or "/",urlencode(q,doseq=True),""))
    except Exception: return str(url).strip()

def clean_title(value):
    text=re.sub(r"\s+"," ",unicodedata.normalize("NFC", unescape(str(value or "")))).strip()
    # Repair only the observed lookalike in an otherwise complete decree suffix.
    return re.sub(r"(?<=/)N[ĐD]-C[Рр](?![\w/-])","NĐ-CP",text,flags=re.I)

def normalize_document_number(value):
    """Accept an identifier at the start of a dedicated number cell, never dates or menu text."""
    value=clean_title(value)
    value=re.sub(r"^(?:số\s*hiệu|số\s*ký\s*hiệu|số)\s*[:：]?\s*", "", value, flags=re.I)
    value=re.sub(r"\s*([/&-])\s*", r"\1", value)
    pattern=r"^([0-9]{1,7}(?:/[0-9]{4})?/[A-ZĐƯƠĂÂÊÔ][A-ZĐƯƠĂÂÊÔ0-9-]*(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*(?:/[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*)?|[0-9]{1,7}-[A-ZĐƯƠĂÂÊÔ][A-ZĐƯƠĂÂÊÔ0-9-]*(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*/[A-ZĐƯƠĂÂÊÔ][A-ZĐƯƠĂÂÊÔ0-9-]*(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*)(?=$|[\s,;:.()])"
    match=re.match(pattern,value,re.I)
    number=match.group(1).upper() if match else ""
    number=re.sub(r"(?<=/)ND-CP$", "NĐ-CP",number)
    number=re.sub(r"(?<=/)QD-", "QĐ-",number)
    number=re.sub(r"(?<=/)TT-BGDDT$", "TT-BGDĐT",number)
    number=re.sub(r"(?<=/)BCDCP$", "BCĐCP",number)
    return re.sub(r"(?<=/)NQ-HDND$", "NQ-HĐND",number)


def reconcile_listing_number(title, value):
    """Repair a known truncated education suffix only with matching own-title evidence.
    A full but conflicting number remains untouched; this is not PDF proof.
    """
    if is_press_release_title(title):
        return ""  # cited number belongs to the underlying instrument
    supplied=normalize_document_number(value)
    kind,own=extract_doc_info(title)
    own=normalize_document_number(own)
    if not supplied:
        return own
    if (kind=="Thông tư" and re.match(r"^\s*Thông tư\s+(?:số\s*)?\d",clean_title(title),re.I)
            and re.fullmatch(r"\d+/20\d{2}/TT-BGD",supplied)
            and own==supplied+"ĐT"):
        return own
    return supplied


def is_legal_news_article(url):
    """Recognize explicit editorial routes, not legal document catalog pages."""
    try:
        parsed=urlsplit(str(url or ""))
        host=(parsed.hostname or "").lower().removeprefix("www.")
        path=parsed.path.casefold()
        if host in {"baochinhphu.vn","cms.baochinhphu.vn","xaydungchinhsach.chinhphu.vn","vpcp.chinhphu.vn"}:
            return bool(re.search(r"-\d{12,}\.htm$",path))
        if host=="kcb.vn":
            return bool(re.fullmatch(r"/tin-tuc/[^/]+\.html",path))
        if host=="luatkimhai.com":
            # The legal-advice CMS publishes Article entries in /cam-nang;
            # its /van-ban catalogue remains a separate document source.
            return bool(re.fullmatch(r"/(?:en/)?cam-nang/[^/]+/?",path))
        if host=="moj.gov.vn":
            # News about drafting is not the proposed legal instrument;
            # dedicated public document/draft routes remain distinct.
            return bool(re.fullmatch(r"/portal/tin-tuc/chi-tiet/[^/]+\.html",path))
        if host=="luatvietnam.vn" or host.endswith(".luatvietnam.vn"):
            return path.endswith("-article.html") or path.startswith("/tin-van-ban-moi/")
        if host=="thuvienphapluat.vn" or host.endswith(".thuvienphapluat.vn"):
            return path.startswith(("/chinh-sach-phap-luat/","/chinh-sach-phap-luat-moi/","/phap-luat/","/hoi-dap-phap-luat/"))
    except ValueError:
        pass
    return False


def has_verified_original_attachment(item):
    """A news article needs matching document-header evidence, not just a PDF URL."""
    from .pdf_file_roles import is_supplement_pdf
    return bool(item.get("attachment_url") and not is_supplement_pdf(item["attachment_url"]) and normalize_document_number(item.get("doc_number"))
                and (item.get("date_source")=="document_first_page" or
                     (item.get("date_source")=="document_law_vote" and item.get("doc_type") in {"Luật","Bộ luật"}
                      and re.fullmatch(r"\d+/20\d{2}/QH\d+",normalize_document_number(item.get("doc_number"))))))


def is_press_release_title(title):
    """Explicit editorial heading, not a legal instrument's own title."""
    return bool(re.match(r"^\s*thông\s+cáo\s+báo\s+chí\b",clean_title(title),re.I))

def is_draft_feedback_report(title):
    """Exclude consultation summaries, not the draft instrument being consulted."""
    low=clean_title(title).casefold()
    # An internal instruction to submit comments on a draft is not the draft
    # itself or a public invitation to comment. Keep actual drafts and broad
    # consultations eligible; only the explicit assignment phrase qualifies.
    if re.match(r"^\s*(?:(?:công văn|văn bản)\s+(?:số\s*)?\d{1,7}/[\wĐđ-]+\s+)?(?:v\s*/\s*v|về việc)\s+giao\s+góp ý\s+(?:hồ sơ\s+dự thảo\b|dự thảo\s+(?:kế hoạch|nghị định|thông tư|quyết định|nghị quyết|luật|văn bản|đề án|chỉ thị)\b)",low):
        return True
    return bool(re.search(r"^\s*(?:bản\s+|bảng\s+|báo cáo\s+|tài liệu\s+)?(?:tổng hợp(?:,?\s+tiếp thu)?|tiếp thu|giải trình)(?:.{0,90})?(?:ý kiến|góp ý)",low))


def government_issued_series(number):
    """Central Government decision/resolution series with known own issuer."""
    return bool(re.fullmatch(r"\d{1,7}/(?:(?:20\d{2}/)?NQ-CP|QĐ-TTG|CT-TTG)",
                             normalize_document_number(number)))


def verified_issued_central_document(title,evidence=None,number=None,doc_type=None):
    """Positive own-document evidence, never a mere draft-related headline.

    A numbered Government decision or resolution can discuss a different
    draft instrument. Only exact labelled official catalogue fields or a
    verified Government original PDF header can remove that draft signal.
    """
    row=evidence or {}
    actual=normalize_document_number(row.get("doc_number"))
    if not government_issued_series(actual) or (number is not None and normalize_document_number(number)!=actual):
        return False
    kind=document_type_from_number(actual)
    if (doc_type is not None and doc_type!=kind) or (row.get("doc_type") and row["doc_type"]!=kind):
        return False
    if row.get("detail_identity_conflict") or row.get("date_conflict") or row.get("non_instrument"):
        return False
    if row.get("title") and clean_title(row["title"])!=clean_title(title):
        return False
    text=clean_title(title)
    # Never let a real invitation/draft title inherit a cited issued number.
    # Strip only an explicit own instrument heading (if one exists).
    heading=re.match(r"^(?:Nghị quyết|Quyết định)\s+(?:số\s*)?(\d{1,7}/(?:20\d{2}/)?(?:NQ-CP|QĐ-TTG))\b",text,re.I)
    if heading:
        if normalize_document_number(heading[1])!=actual:
            return False
        text=re.sub(r"^\s*(?:của\s+(?:Chính phủ|Thủ tướng Chính phủ)\s*)?[:–—-]?\s*","",text[heading.end():],flags=re.I)
    if re.match(r"^(?:(?:về việc|v/v)\s+)?(?:dự thảo|du thao|hồ sơ dự thảo|bản dự thảo|lấy ý kiến|lay y kien|xin ý kiến|góp ý|mời góp ý|đề nghị góp ý)\b",text,re.I):
        return False
    issuer=issuer_from_document_number(actual)
    if not issuer or (row.get("structured_agency_evidence") is True and clean_title(row.get("agency")).casefold()!=issuer.casefold()):
        return False
    header=row.get("header_evidence") is True and row.get("date_source")=="document_first_page"
    day=parse_date((row.get("verified_date") or row.get("issue_date")) if header else (row.get("issue_date") or (row.get("verified_date") if str(row.get("date_basis","")).startswith("issue_date") else None)))
    year=re.search(r"/(20\d{2})/",actual)
    if row.get("verified_date") and row.get("issue_date"):
        stored_day=parse_date(row["verified_date"])
        issue_day=parse_date(row["issue_date"])
        if not stored_day or not issue_day or stored_day.date()!=issue_day.date():
            return False
    if not day or (year and day.year!=int(year[1])):
        return False
    if header and row.get("attachment_kind")=="pdf" and clean_title(row.get("agency")).casefold()==issuer.casefold():
        try:
            p=urlsplit(row.get("attachment_url") or "")
            if (p.scheme=="https" and p.hostname=="datafiles.chinhphu.vn"
                    and p.port in (None,443) and not p.username and not p.password and not p.query and not p.fragment
                    and p.path.startswith("/cpp/files/vbpq/") and p.path.lower().endswith(".pdf")):
                return True
        except (TypeError,ValueError):
            pass
    # Provenance must come from the official list or the matching labelled
    # detail; a third-party link and a structured-looking number are not enough.
    return bool(government_resolution_detail_key(row.get("source_url") or row.get("link"))
                and row.get("structured_number_evidence") is True
                and row.get("structured_issue_date_evidence") is True
                and (row.get("government_catalogue_origin") is True
                     or (row.get("government_catalogue_detail_evidence") is True
                         and row.get("structured_agency_evidence") is True
                         and clean_title(row.get("agency")).casefold()==issuer.casefold())))


def is_draft_title(title,evidence=None,number=None,doc_type=None):
    return _is_draft_title(clean_title(title)) and not verified_issued_central_document(title,evidence,number,doc_type)


def classify_document(title,agency="",doc_type="",doc_number="",source_url="",*,evidence=None):
    issued=verified_issued_central_document(title,evidence,doc_number,doc_type) if _is_draft_title(clean_title(title)) else False
    return _classify_document(title,agency,doc_type,doc_number,source_url,issued_instrument=issued)

def extract_government_announcement(text):
    """A government signing statement is a lead, not an original-file receipt."""
    text=clean_title(text)
    marker=re.search(r"\(Chinhphu\.vn\)\s*[-–—]?\s*",text,re.I)
    if marker:
        text=text[marker.end():]
    # Restrict the actor to a government office holder, optional proper name,
    # and an explicit signing verb. A statement merely referring to a prior
    # document or requesting someone sign it is not evidence.
    name=r"(?-i:[A-ZÀ-ỸĐ][a-zà-ỹđ]+)(?:\s+(?-i:[A-ZÀ-ỸĐ][a-zà-ỹđ]+)){1,5}"
    actor=r"(?:Chính phủ|(?:Phó\s+)?Thủ tướng(?:\s+(?:Chính phủ|Thường trực))?(?:\s+"+name+r")?)"
    label=r"(Nghị định|Nghị quyết|Quyết định|Chỉ thị)"
    m=re.match(r"^(?:Thay mặt Chính phủ,\s*)?"+actor+r"\s+(?:đã\s+|vừa\s+)?(?:ký(?:\s+ban\s+hành)?|ban\s+hành)\s+"+label+
               r"\s+(?:số\s*)?(\d{1,7}(?:/20\d{2})?/(?:NĐ-CP|NQ-CP|QĐ-TTg|CT-TTg))\s+ngày\s+(\d{1,2}/\d{1,2}/20\d{2}|\d{1,2}\s+tháng\s+\d{1,2}\s+năm\s+20\d{2})(?!\d)",text,re.I)
    if not m:
        return {}
    number=normalize_document_number(m[2])
    kind=document_type_from_number(number)
    day=parse_date(m[3])
    if not day or not number or not kind or kind.casefold()!=m[1].casefold():
        return {}
    if re.match(r"^\d+/20\d{2}/",number) and str(day.year)!=number.split("/")[1]:
        return {}
    return {"doc_number":number,"doc_type":kind,"issue_date":day.date().isoformat(),
            "agency":issuer_from_document_number(number)}


def government_subject_only_citation(title,number,evidence=None):
    """An amendment subject at an official catalogue URL is not its own ID.

    The actual labelled catalogue number or verified header remains authoritative.
    A bare subject containing the old instrument's reference is only a lead.
    Scope to exact Government detail routes and explicit amendment wording.
    """
    row=evidence or {}
    number=normalize_document_number(number)
    if (not number or not government_resolution_detail_key(row.get("source_url") or row.get("link"))
            or (normalize_document_number(row.get("doc_number"))==number
                and (any(row.get(k) for k in ("structured_number_evidence","catalog_number_evidence","header_evidence"))
                     or row.get("date_source")=="document_first_page"))):
        return False
    subject=clean_title(title)
    return bool(re.match(r"^(?:Sửa đổi(?:\s*,\s*bổ sung)?|Bổ sung|Bãi bỏ|Thay thế)\s+",subject,re.I)
                and re.search(r"(?<![\w/])"+re.escape(number)+r"(?![\w/&-])",subject,re.I))


def local_rollout_cited_resolution(title):
    """A bare implementation subject is not the cited HĐND instrument."""
    match=re.match(r"^\s*(?:triển khai(?:\s+thực hiện)?|tổ chức thực hiện|hướng dẫn thực hiện|thực hiện|phổ biến|quán triệt)\s+nghị quyết\s+(?:số\s*[:：]?\s*)?(\d{1,7}/(?:20\d{2}/)?NQ-H[ĐD]ND)(?![\w/&-])",clean_title(title),re.I)
    return normalize_document_number(match[1]) if match else ""


def unverified_listing_citation(title,number,evidence=None):
    """Reject a cited instrument masquerading as a separate unstructured own number."""
    evidence=evidence or {}
    if government_subject_only_citation(title,number,evidence):
        return True
    if any(evidence.get(k) for k in ("structured_number_evidence","catalog_number_evidence","header_evidence")) or evidence.get("date_source")=="document_first_page":
        return False
    kind,own=extract_doc_info(title)
    number=normalize_document_number(number)
    if number and number==local_rollout_cited_resolution(title):
        return True
    if is_press_release_title(title) and number:
        return True
    if not kind or not number or own:
        return False
    # Preserve actual separately supplied IDs unless the title itself contains
    # that exact cited number under an incompatible leading instrument type.
    leading=re.match(r"^\s*"+re.escape(kind)+r"\b",clean_title(title),re.I)
    inferred=document_type_from_number(number)
    return bool(leading and inferred and inferred!=kind and re.search(r"(?<![\w/])"+re.escape(number)+r"(?![\w/&-])",clean_title(title),re.I))


def extract_doc_info(title):
    """Extract a document's own type/number, prioritizing its own prefix over citations."""
    title=clean_title(title)
    title=re.sub(r"^Bộ luật\b","Luật",title,flags=re.I)
    if not title or is_press_release_title(title) or local_rollout_cited_resolution(title):
        return None,None
    statement=extract_government_announcement(title)
    if statement:
        return statement["doc_type"],statement["doc_number"]
    # Do not let a Government news excerpt appended to a headline supply an
    # unrelated number when no positive signing statement can be parsed.
    title=re.split(r"\(Chinhphu\.vn\)\s*[-–—]?",title,maxsplit=1,flags=re.I)[0].strip()
    low=title.casefold()
    if any(low==j or (len(low)<55 and j in low) for j in JUNK_EXACT):
        return None,None

    labels=(
        "Nghị quyết liên tịch","Văn bản hợp nhất","Pháp lệnh","Nghị định",
        "Thông tư","Quyết định","Nghị quyết","Chỉ thị","Công văn","Kết luận",
        "Thông báo","Công điện","Kế hoạch","Báo cáo","Hướng dẫn","Giấy mời",
        "Luật","Lệnh"
    )
    leading=None
    for label in labels:
        if re.match(r"^\s*"+re.escape(label)+r"\b",title,re.I):
            leading=label
            break

    # First, take a number immediately following the document's own label.
    # This prevents a later citation (e.g. a decree being implemented) from
    # replacing the local resolution/dispatch number.
    number_pattern=r"([0-9]{1,7}(?:/[0-9]{4})?/[A-ZĐƯƠĂÂÊÔ][A-ZĐƯƠĂÂÊÔ0-9-]*(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*(?:/[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*)?|[0-9]{1,7}-[A-ZĐƯƠĂÂÊÔ][A-ZĐƯƠĂÂÊÔ0-9-]*(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*/[A-ZĐƯƠĂÂÊÔ][A-ZĐƯƠĂÂÊÔ0-9-]*(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*)"
    # A compound Party notification heading identifies its own TB number,
    # not a separately cited conclusion or an arbitrary notification series.
    if leading=="Thông báo":
        own=re.match(r"^\s*Thông báo\s+kết luận\s+số\s+(\d+-TB/CQTTBCĐ)(?![\w/&-])",title,re.I)
        if own:
            return leading,normalize_document_number(own[1])
    if leading:
        after=title[len(leading):].lstrip()
        immediate=re.match(r"(?:số\s*)?"+number_pattern+r"(?![\w/&-])",after,re.I)
        if immediate:
            return leading,immediate.group(1).upper().rstrip(".,;:)")

    # Official dispatches often start with "Văn bản số ... V/v".
    letter=re.search(
        r"(?:văn bản\s+)?(?:số\s*[:：]?\s*)?([0-9]{1,7}/[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*)\s+V/v\b",
        title,re.I
    )
    if letter:
        return "Công văn",letter.group(1).upper().rstrip(".,;:)")
    # V/v is a subject prefix, not proof that the cited resolution is the
    # document itself. Let structured metadata or the file header supply its ID.
    if re.match(r"^v\s*/\s*v(?:\b|:)",title,re.I):
        return "Công văn",None
    if re.match(r"^tờ\s+trình\b",title,re.I):
        # A proposal may cite a resolution but cannot inherit its number.
        own=re.match(r"^tờ\s+trình\s+(?:số\s*[:：]?\s*)?(\d[\w/Đ&-]+)",title,re.I)
        return "Tờ trình",(normalize_document_number(own[1]) or None) if own else None

    patterns=(
        r"(?<![A-Z0-9])([0-9]{1,7}/20[0-9]{2}/(?:NĐ-CP|NQ-CP|NQ-HĐND|NQ-HDND|NQ-QH[0-9]+|NQ-UBTVQH[0-9]+|TT-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|QĐ-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|QD-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|CT-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|TB-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|KH-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|BC-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|HD-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|VBHN-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|QH[0-9]+|UBTVQH[0-9]+))",
        r"(?<![A-Z0-9])([0-9]{1,7}-(?:NQ|CT|KL|TB|KH|BC|HD|QĐ|QD|NQLT)/[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*)",
        r"(?<![A-Z0-9])([0-9]{1,7}/(?:VPCP|BTC|BTP|BYT|BXD|BCT|BNV|BGDĐT|BCA|BQP|BHXH|TTCP|BKHCN|BNNMT|BTNMT|TCT|TCHQ|NHNN|KTNN|SYT|SXD|STC|SNV|SGDĐT|UBND|HĐND|HDND)-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*)",
        r"(?<![A-Z0-9])([0-9]{1,7}/(?:[0-9]{4}/)?(?:NĐ-CP|NQ-CP|NQ-HĐND|NQ-HDND|NQ-QH[0-9]+|NQ-UBTVQH[0-9]+|TT-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|QĐ-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|QD-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|CT-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|TB-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|KH-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|BC-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|HD-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|VBHN-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*|QH[0-9]+|UBTVQH[0-9]+))",
        r"(?<![A-Z0-9])([0-9]{1,7}/[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*-[A-ZĐƯƠĂÂÊÔ0-9-]+(?:&[A-ZĐƯƠĂÂÊÔ0-9-]+)*)"
    )
    matches=[]
    for pattern in patterns:
        matches.extend(re.finditer(pattern+r"(?![\w/&-])",title,re.I))
    if matches:
        # Prefer a local administrative number if the title is a local instrument
        # and the first reference is a central document cited in its subject.
        chosen=matches[0]
        number=chosen.group(1).upper().rstrip(".,;:)")
        if leading:
            expected_codes={
                "Nghị định":("NĐ-CP",),
                "Thông tư":("TT-",),
                "Luật":("QH",),
                "Pháp lệnh":("UBTVQH",),
                "Nghị quyết":("NQ-", "QH", "UBTVQH"),
                "Nghị quyết liên tịch":("NQLT", "NQ-"),
                "Quyết định":("QĐ-", "QD-"),
                "Chỉ thị":("CT-",),
                "Công văn":("VPCP-", "BTC-", "BTP-", "BYT-", "BXD-", "BCT-", "BNV-", "SGDĐT-", "SNV-", "SXD-", "UBND-"),
                "Kết luận":("KL",),
                "Thông báo":("TB-",),
                "Công điện":("CĐ-", "CD-"),
                "Kế hoạch":("KH-",),
                "Báo cáo":("BC-",),
                "Hướng dẫn":("HD-",),
                "Văn bản hợp nhất":("VBHN-",),
            }
            expected=expected_codes.get(leading,())
            if expected:
                own=next((m.group(1).upper().rstrip(".,;:)") for m in matches
                         if any(m.group(1).upper().split("/")[-1].startswith(code) for code in expected)),None)
                if own:
                    return leading,own
            # If the title begins with a document type but only cites another
            # instrument, do not borrow that cited number as its own identifier.
            return leading,None
        if leading:
            return leading,number
        kind=document_type_from_number(number)
        if kind:
            return kind,number
        if re.search(r"/(?:VPCP|BTC|BTP|BYT|BXD|BCT|BNV|BGDĐT|BCA|BQP|BHXH|TTCP|SYT|SXD|STC|SNV|UBND|HĐND|HDND)-",number,re.I):
            return "Công văn",number
        return None,None

    if leading:
        return leading,None
    return None,None

def is_amendment_title(title):
    low = clean_title(title).casefold()
    return any(term in low for term in (
        "sửa đổi", "sửa đổi, bổ sung", "bổ sung", "thay thế", "bãi bỏ",
        "điều chỉnh", "amendment",
    ))


def _as_vietnam_naive_datetime(value):
    """Normalize date values to naive Vietnam-local time before subtraction.

    Date parsing intentionally stores calendar dates without timezone data,
    while the scan clock is timezone-aware. Comparing them directly raises
    TypeError and aborts an entire scan.
    """
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(ZoneInfo("Asia/Ho_Chi_Minh")).replace(tzinfo=None)
    return value


def is_too_old(title,doc_number="",max_days=60,published_date=None,now=None,issue_date=None,*,evidence=None):
    """Exclude proven-old instruments without mistaking a repost date for issue date.

    The year in the document's own identifier proves that a 2018/2019/2020
    instrument is outside a 60-day window. For a current-year instrument, the
    year alone is insufficient; use an actual issue date or a source date.
    """
    current = _as_vietnam_naive_datetime(
        now or datetime.now(ZoneInfo("Asia/Ho_Chi_Minh"))
    )
    # A draft may cite an old instrument while itself being newly published.
    # Its citation number is not the draft's own issuance year.
    if is_draft_title(title,evidence,doc_number):
        posted = _as_vietnam_naive_datetime(parse_date(published_date))
        return bool(posted and (current-posted).days > max_days)
    d, _basis = resolve_document_date(title, published_date, issue_date=issue_date, today=current.date())
    d = _as_vietnam_naive_datetime(d)
    if d and (current-d).days > max_days:
        return True
    if d and _basis == "issue_date":
        return False
    number = str(doc_number or "").strip().upper()
    match = re.match(r"^\s*\d{1,7}/(20\d{2})/(?:NĐ-CP|TT-[A-ZĐƯĂÂÊÔ0-9-]+|VBHN-[A-Z0-9-]+)\s*$", number)
    if match:
        try:
            if (current-datetime(int(match.group(1)),12,31)).days > max_days:
                return True
        except (TypeError, ValueError):
            pass
    return False


def classify_and_score(title,agency,doc_type,doc_number,group,published_date=None,issue_date=None,*,evidence=None):
    from .school_law import internal_school_plan
    if internal_school_plan(title,doc_number,doc_type,evidence):
        return False,98
    if (normalize_document_number(doc_number) and normalize_document_number(doc_number)==local_rollout_cited_resolution(title)
            and unverified_listing_citation(title,doc_number,evidence)):
        return False,96
    if local_organizer_decision(doc_number,agency) and not is_relevant_local_document(title,doc_type,doc_number):
        return False,98
    if local_dispatch_body(doc_number) and not local_dispatch_agency_matches(doc_number,agency):
        return False,95
    if is_draft_feedback_report(title): return False,95
    if is_local_scope(group,agency) and is_local_central_rollout(title,doc_type,doc_number): return False,96
    if is_too_old(title,doc_number,60,published_date,issue_date=issue_date,evidence=evidence): return False,99

    # Individual/case-specific outcomes are not useful to this collection,
    # regardless of whether they come from a central or local portal.
    if is_personal_or_one_off_document(title,doc_type,doc_number):
        return False,98

    local_scope = is_local_scope(group,agency) or bool(re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?QĐ-CTUBND",normalize_document_number(doc_number)))
    document_signals = f"{title} {doc_number}".casefold()
    central_document = (
        any(x in document_signals for x in CENTRAL_SIGNALS)
        or bool(re.search(r"(?:/NĐ-CP|/NQ-CP|/QĐ-TTG|/CT-TTG|/TT-[A-ZĐ0-9-]+|/QH[0-9]+|/VBHN-[A-Z0-9-]+)$", str(doc_number), re.I))
    )
    # Local portals are discovery channels, not a reason to ingest every
    # provincial dispatch. Accept a central instrument only when its own
    # title, extracted type and central issuer number agree.
    if local_scope:
        title_type_match = re.match(
            r"^\s*(Luật|Nghị định|Thông tư|Nghị quyết|Quyết định|Chỉ thị|"
            r"Văn bản hợp nhất|Công văn)\b", clean_title(title), re.I
        )
        central_refs_in_number = extract_central_references(doc_number, limit=1)
        direct_central_title = bool(
            title_type_match
            and title_type_match.group(1).casefold() == clean_title(doc_type).casefold()
            and central_refs_in_number
        )
        if direct_central_title:
            return True,10

        central_references = extract_central_references(title)
        central_reference = bool(central_references)
        rollout_language = bool(re.search(
            r"\b(?:triển khai|tổ chức thực hiện|hướng dẫn thực hiện|thực hiện|"
            r"phổ biến|quán triệt)\b",
            clean_title(title), re.I
        ))
        local_rollout = bool(
            rollout_language
            and doc_type in {"Công văn", "Kế hoạch", "Thông báo", "Hướng dẫn"}
            and re.search(r"\b(?:triển khai|thực hiện|hướng dẫn thực hiện|phổ biến|quán triệt)\b",
                          clean_title(title), re.I)
        )
        # Do not collect a local dispatch merely because it implements another
        # local plan/decision. A central reference is handled by the separate
        # central-original lookup pipeline.
        if local_rollout:
            return False,96

        if not is_relevant_local_document(title,doc_type,doc_number):
            return False,97
        has_local_issuing_number = bool(
            re.search(r"\b[0-9]{1,7}(?:/[0-9]{4})?/[A-ZĐƯƠĂÂÊÔ0-9-]+", str(doc_number), re.I)
            and not extract_central_references(doc_number)
        )
        if central_reference and (
            doc_type == "Công văn"
            or (
                rollout_language
                and doc_type in {"Thông báo","Kế hoạch","Hướng dẫn","Nghị định",
                                 "Thông tư","Nghị quyết","Quyết định","Chỉ thị","Luật"}
                and not has_local_issuing_number
            )
        ):
            return False,96
        return True,30

    c=classify_document(title,agency,doc_type,doc_number,evidence=evidence)
    if c=="Dự thảo": return True,12
    if c=="Văn bản Đảng": return True,13
    if c=="Công văn": return True,14
    s=f"{title} {agency} {doc_number}".casefold()
    if central_document or any(x in s for x in CENTRAL_SIGNALS) or doc_type in {"Luật","Nghị định","Thông tư","Văn bản hợp nhất"}:
        return True,10+{"Luật":1,"Nghị quyết":2,"Nghị định":3,"Thông tư":4,"Văn bản hợp nhất":5,"Quyết định":6,"Chỉ thị":7}.get(doc_type,9)
    return True,20


def requires_land_case_header(title, doc_type="", doc_number=""):
    """An opaque notice headline needs the actual administrative scope."""
    number=normalize_document_number(doc_number)
    if clean_title(doc_type).casefold()!="thông báo" or not re.fullmatch(r"\d{1,7}/TB-UBND",number):
        return False
    text=clean_title(title).casefold()
    text=re.sub(r"^thông báo(?:\s+(?:số\s*)?\d+/tb-ubnd)?\s*[:.\-–]?\s*","",text)
    return bool(re.fullmatch(r"(?:về việc\s+|v/v\s*)?thu hồi đất do vi phạm pháp luật về đất đai[.]?",text))


def land_case_review_lead(item,source):
    """Keep ambiguous notices in the original-file review lane, not main Sheet."""
    number=normalize_document_number(item.get("doc_number"))
    kind=item.get("doc_type") or document_type_from_number(number)
    if not requires_land_case_header(item.get("title",""),kind,number) or item.get("land_case_specific") is True:
        return {}
    link=canonicalize_url(item.get("source_url") or item.get("link"))
    if not link or not urlsplit(link).scheme in {"http","https"}:
        return {}
    return {**item,"link":link,"doc_number":number,"doc_type":kind,
            "source_group":source.get("group","Địa phương"),
            "require_original_header":True,"require_land_case_header":True,
            "review_lead":True,"reason":"Thông báo thu hồi đất chưa rõ phạm vi áp dụng; cần đối chiếu bản gốc.",
            "verification_priority":40}


def danang_number_only_title(title, number, link):
    """A portal document number alone says nothing about its policy relevance."""
    if not danang_detail_key(link):
        return False
    own=normalize_document_number(number)
    if not own:
        return False
    text=clean_title(title)
    kind=document_type_from_number(own)
    if kind:
        text=re.sub(r"^"+re.escape(kind)+r"\s+","",text,flags=re.I)
    text=re.sub(r"^số\s+","",text,flags=re.I)
    return text.strip(" :.-–").casefold()==own.casefold()



def local_pdf_missing_subject(title,doc_type,number,link):
    """Keep a verified-file lead, not a number-only result, on exact public provincial attachment routes."""
    try:
        p=urlsplit(str(link or ""))
        if p.scheme!="https" or p.username or p.password or p.port not in (None,443):
            return False
        from .daklak_detail import detail_key as daklak_detail_key
        detail=bool(daklak_detail_key(link))
        if not detail and not p.path.lower().endswith(".pdf"):
            return False
        school=(p.hostname=="thcsnguyenhuetanphu.hcm.edu.vn" and p.path.startswith("/tai/")
                and bool(re.fullmatch(r"[1-9]\d*/QĐ-NH",normalize_document_number(number))))
        daklak=detail or (p.hostname=="vpubnd.daklak.gov.vn" and p.path.startswith("/CMS/Content/VanBan/"))
        lamdong=p.hostname=="storage-vnportal.vnpt.vn" and bool(re.fullmatch(r"/gov-ldg/\d+/vanban/[^/]+\.pdf",p.path,re.I))
        ninhbinh=p.hostname=="storage-vnportal.vnpt.vn" and bool(re.fullmatch(
            r"/nbh-ubnd/2925/Năm 20\d{2}/Quyết định/[^/]+\.pdf",unquote(p.path),re.I))
        if not (daklak or lamdong or ninhbinh or school):
            return False
    except ValueError:
        return False
    own=normalize_document_number(number)
    if ninhbinh:
        if doc_type!="Văn bản hợp nhất" or not re.fullmatch(r"\d{1,7}/20\d{2}/VBHN-QĐ-UBND",own):
            return False
    elif not own or doc_type not in ({"Quyết định","Kế hoạch","Báo cáo"} if lamdong else {"Quyết định","Kế hoạch"}):
        return False
    text=re.sub(r"^"+re.escape(doc_type)+r"\s+","",clean_title(title),flags=re.I)
    text=re.sub(r"^số\s+","",text,flags=re.I)
    return text.strip(" :.-–").casefold()==own.casefold()


# Compatibility for callers/tests of the earlier Đắk Lắk-only guard.
daklak_pdf_missing_subject=local_pdf_missing_subject


def verified_local_policy_plan(title,doc_type,number,agency,evidence):
    """Keep verified local implementation plans with concrete social policy scope.

    A source article citing a central decision is not equivalent to a signed
    provincial plan with its own number and public-welfare subject.
    """
    # Own-number catalogue social-housing plans are not generic notices.
    row=evidence or {}
    if (doc_type=="Kế hoạch" and re.fullmatch(r"\d{1,7}/KH-UBND",normalize_document_number(number))
            and parse_date(row.get("issue_date")) and agency and agency==catalogue_local_issuer(title,number,doc_type,row)
            and re.search(r"\bnhà ở xã hội\b",title,re.I)
            and not is_personal_or_one_off_document(title,doc_type,number)):
        return True
    return bool(doc_type=="Kế hoạch" and re.fullmatch(r"\d{1,7}/KH-UBND",normalize_document_number(number))
                and re.match(r"^(?:ubnd|ủy ban nhân dân)\s+(?:tỉnh|thành phố)\s+\S",clean_title(agency),re.I)
                and (evidence or {}).get("date_source")=="document_first_page"
                and (evidence or {}).get("header_evidence") is True
                and normalize_document_number((evidence or {}).get("doc_number"))==normalize_document_number(number)
                and has_verified_original_attachment(evidence or {})
                and re.search(r"\ban sinh xã hội\b",title,re.I)
                and re.search(r"\bhỗ trợ người yếu thế\b",title,re.I)
                and not is_draft_title(title) and not is_personal_or_one_off_document(title,doc_type,number))


def classify_for_delivery(title,agency,doc_type,doc_number,group,published_date=None,issue_date=None,*,evidence=None):
    """Keyword relevance ranks proven local instruments, not their eligibility.
    Do not bypass age, identity, personal-case or rollout/citation safeguards.
    """
    row=evidence or {}
    if (is_legal_news_article(row.get("source_url") or row.get("link"))
            and not has_verified_original_attachment(row)):
        return False,95
    from .mst_consolidated import unverified_reference
    from .official_subject_original import pending as subject_pending
    if unverified_reference({**row,"title":title,"doc_number":doc_number}) or subject_pending({**row,"title":title,"doc_number":doc_number,"doc_type":doc_type}):
        return False,95
    from .provincial_detail_issuer import issuer_pending as provincial_issuer_pending
    if provincial_issuer_pending(doc_number,row):
        return False,95
    from .angiang_detail import catalogue_status as angiang_catalogue_status
    if local_organizer_decision(doc_number,agency) and not is_relevant_local_document(title,doc_type,doc_number):
        return False,98
    if angiang_catalogue_status(title,doc_number,doc_type,row,issue_date)=="pending":
        return False,95
    if government_resolution_catalogue_status(title,doc_number,doc_type,row,issue_date)=="pending":
        return False,95  # Date alone is not a Government resolution's own metadata.
    if (danang_number_only_title(title,doc_number,row.get("source_url") or row.get("link"))
            or local_pdf_missing_subject(title,doc_type,doc_number,row.get("attachment_url") or row.get("link"))):
        return False,95
    if (verified_local_policy_plan(title,doc_type,doc_number,agency,row) and parse_date(issue_date)
            and not is_too_old(title,doc_number,60,published_date,issue_date=issue_date)):
        return True,30
    if requires_land_case_header(title,doc_type,doc_number):
        # The generic heading does not establish public policy. Retain the
        # review record unless separate original-file evidence determines scope.
        return False,98 if (evidence or {}).get("land_case_specific") is True else 95
    keep,priority=classify_and_score(title,agency,doc_type,doc_number,group,published_date,issue_date,evidence=row)
    if keep or priority!=97:
        return keep,priority
    row=evidence or {}
    number=normalize_document_number(doc_number)
    anchored=bool(number and not extract_central_references(number)
                  and re.search(r"/(?:20\d{2}/)?(?:QĐ|NQ|CT|KH|HD|HĐ)-[A-ZĐ0-9-]+$",number,re.I))
    verified=has_verified_original_attachment(row) or bool(row.get("structured_issue_date_evidence")
        and (row.get("structured_number_evidence") or row.get("catalog_number_evidence")))
    # Own year-qualified provincial normative catalogue records already have
    # a labelled issue date. Keep a generic repeal for later subject review
    # instead of losing it merely because the publisher shortened the title.
    issued=parse_date(issue_date)
    catalog_day=parse_date(row.get("issue_date"))
    verified=verified or bool(re.fullmatch(r"\d{1,7}/20\d{2}/(?:QĐ-UBND|QĐ-CTUBND|NQ-HĐND)",number)
        and issued and catalog_day and issued.date()==catalog_day.date()
        and agency and agency==catalogue_local_issuer(title,number,doc_type,row))
    title_kind,title_number=extract_doc_info(title)
    if (anchored and verified and parse_date(issue_date) and doc_type in {"Quyết định","Nghị quyết","Chỉ thị","Kế hoạch","Hướng dẫn"}
            and title_kind==doc_type and (not title_number or normalize_document_number(title_number)==number)):
        return True,40
    return keep,priority


def is_local_central_rollout(title, doc_type="", doc_number=""):
    """True only for local implementation notices citing a numbered central instrument."""
    text = clean_title(title)
    rollout = bool(re.search(
        r"\b(?:triển khai|tổ chức thực hiện|hướng dẫn thực hiện|thực hiện|"
        r"phổ biến|quán triệt)\b", text, re.I
    ))
    eligible_type = clean_title(doc_type).casefold() in {
        "công văn", "kế hoạch", "thông báo", "hướng dẫn"
    }
    # A commune notice may be mislabeled as the type of the cited instrument.
    notice_prefix=bool(re.match(r"^\s*(?:v\s*/\s*v|về việc|triển khai|thực hiện|phổ biến|quán triệt)\b",text,re.I))
    return bool(rollout and (eligible_type or notice_prefix) and extract_central_references(text))


def extract_central_references(text, limit=20):
    """Extract explicitly numbered central instruments cited in local material."""
    found = []
    seen = set()
    for match in CENTRAL_REFERENCE_REGEX.finditer(clean_title(text)):
        number = match.group(1).upper().rstrip(".,;:)")
        if number not in seen:
            seen.add(number)
            found.append(number)
        if len(found) >= max(0, int(limit)):
            break
    return found



def document_type_from_number(doc_number):
    number=str(doc_number or "").strip().upper()
    if not number or number=="ĐANG CẬP NHẬT":
        return ""
    parts=number.split("/")
    suffix=parts[-1]
    if re.fullmatch(r"\d+-(?:NQ|CT|KL|TB|KH|BC|HD|QĐ|QD|NQLT|CV|QC)/TW",number):
        # Party numbers use a type code before /TW, rather than a suffix
        # such as CT-TTg. Exact own identifiers only.
        return {"NQ":"Nghị quyết","CT":"Chỉ thị","KL":"Kết luận","TB":"Thông báo",
                "KH":"Kế hoạch","BC":"Báo cáo","HD":"Hướng dẫn","QĐ":"Quyết định",
                "QD":"Quyết định","NQLT":"Nghị quyết liên tịch","CV":"Công văn",
                "QC":"Quy chế"}.get(parts[-2].split("-")[-1],"")
    # Dedicated, independently observed Party office instrument series.
    if re.fullmatch(r"\d+-TB/CQTTBCĐ",number):
        return "Thông báo"
    if re.fullmatch(r"\d+-HD/(?:BTGTW|BTCTW)",number):
        return "Hướng dẫn"
    if re.fullmatch(r"\d+-(?:QĐ|QD)/(?:VPTW|BTCTW)",number):
        return "Quyết định"
    if suffix=="TW" and len(parts)>1:
        suffix=parts[-2].split("-")[-1]
    if suffix.startswith("VBHN-"): return "Văn bản hợp nhất"
    if suffix.startswith("UBTVQH"): return "Pháp lệnh"
    if suffix.startswith("NQLT"): return "Nghị quyết liên tịch"
    if suffix in {"L-CTN","LCTN"}: return "Lệnh"
    if suffix=="NĐ-CP": return "Nghị định"
    if suffix.startswith("TT-"): return "Thông tư"
    if suffix.startswith("NQ-"): return "Nghị quyết"
    if suffix=="KL": return "Kết luận"
    if suffix.startswith(("QĐ-","QD-")): return "Quyết định"
    if suffix.startswith("CT-"): return "Chỉ thị"
    if suffix.startswith("TB-"): return "Thông báo"
    if suffix.startswith("BC-"): return "Báo cáo"
    if suffix.startswith("KH-"): return "Kế hoạch"
    if suffix.startswith("TTR-"): return "Tờ trình"
    if suffix.startswith("HD-"): return "Hướng dẫn"
    if suffix.startswith(("CD-","CĐ-")): return "Công điện"
    if re.fullmatch(r"QH[0-9]+",suffix): return ""  # Shared by laws and resolutions; require explicit evidence.
    if suffix.split("-")[0] in {
        "VPCP","BTC","BTP","BYT","BXD","BCT","BNV","BGDĐT","BCA","BQP",
        "BHXH","TTCP","BKHCN","BNNMT","BNN","BTNMT","BTTTT","TCT","TCHQ",
        "NHNN","KTNN","BDTTG"
    }:
        return "Công văn"
    return ""


def resolve_ambiguous_dispatch_type(title, doc_number, inferred_type):
    """CT- can be an agency code, not necessarily the abbreviation for Chỉ thị.

    A matching explicit document label is stronger than that ambiguous prefix.
    Do not adopt a number from a cited instrument or change other document types.
    """
    if inferred_type != "Chỉ thị":
        return inferred_type
    title_type, title_number = extract_doc_info(title)
    normalized = normalize_document_number(doc_number)
    if (normalized and title_type == "Công văn"
            and normalize_document_number(title_number) == normalized):
        return "Công văn"
    return inferred_type


def issuer_from_document_number(doc_number):
    number=normalize_document_number(doc_number)
    if not number:
        return ""
    suffix=number.split("/")[-1]
    if suffix in {"NĐ-CP", "NQ-CP", "KH-CP"}:
        return "Chính phủ"
    # The reorganized national Customs agency uses QĐ-CHQ. Limit the mapping
    # to the observed decision series; TCHQ remains historical and distinct.
    if suffix in {"QĐ-CHQ", "QD-CHQ"}:
        return "Cục Hải quan"
    if suffix.startswith("NQ-UBTVQH"):
        return "Ủy ban Thường vụ Quốc hội"
    if suffix.startswith("NQ-QH") or re.fullmatch(r"QH[0-9]+",suffix):
        return "Quốc hội"
    if suffix.endswith("-TTG") or suffix in {"QĐ-TTG", "CT-TTG", "KH-TTG"}:
        return "Thủ tướng Chính phủ"
    # Exact observed year-qualified consolidated-law series: the consolidator
    # is the National Assembly Office, not the National Assembly that passed
    # the underlying law. Do not treat LQ or VPQH as a general issuer code.
    if re.fullmatch(r"\d{1,7}/20\d{2}/VBHN-LQ-VPQH",number):
        return "Văn phòng Quốc hội"
    if suffix.startswith("VBHN-"):
        suffix=suffix[len("VBHN-"):]
        # A composite consolidated decree/circular names the consolidating
        # Ministry in the final code, not the original instrument's issuer.
        if re.fullmatch(r"(?:NĐ|ND|TT)-[A-ZĐ0-9]+",suffix):
            suffix=suffix.split("-",1)[1]
    parts=suffix.split("-")
    issuer=parts[1] if parts[0] in {"TT","QĐ","QD","CT","TB","BC","KH","HD","CD","CĐ","CV"} and len(parts)>1 else parts[0]
    agencies={
        "BTC":"Bộ Tài chính","BTP":"Bộ Tư pháp","BYT":"Bộ Y tế","BNG":"Bộ Ngoại giao",
        "BXD":"Bộ Xây dựng","BCT":"Bộ Công Thương","BNV":"Bộ Nội vụ",
        "BGDĐT":"Bộ Giáo dục và Đào tạo","BCA":"Bộ Công an","BQP":"Bộ Quốc phòng",
        "BHXH":"Bảo hiểm xã hội Việt Nam","TTCP":"Thanh tra Chính phủ",
        "BKHCN":"Bộ Khoa học và Công nghệ","BNNMT":"Bộ Nông nghiệp và Môi trường",
        "BNN":"Bộ Nông nghiệp và Phát triển nông thôn","BTNMT":"Bộ Tài nguyên và Môi trường",
        "BTTTT":"Bộ Thông tin và Truyền thông","TCT":"Tổng cục Thuế",
        "TCHQ":"Tổng cục Hải quan","VPCP":"Văn phòng Chính phủ",
        "NHNN":"Ngân hàng Nhà nước Việt Nam","KTNN":"Kiểm toán Nhà nước",
        "BDTTG":"Bộ Dân tộc và Tôn giáo",
        "BVHTTDL":"Bộ Văn hóa, Thể thao và Du lịch",
        "TANDTC":"Tòa án nhân dân tối cao"
    }
    return agencies.get(issuer,"")


def local_dispatch_body(number):
    """Own-number prefixes that explicitly name a local council or committee."""
    match=re.fullmatch(r"\d{1,7}/(UBND|HĐND|HDND)-[A-ZĐƯƠĂÂÊÔ0-9-]+",
                       normalize_document_number(number))
    if not match:
        return ""
    return "HĐND" if match[1] in {"HĐND","HDND"} else "UBND"


def local_dispatch_agency_matches(number,agency):
    body=local_dispatch_body(number)
    name=clean_title(agency)
    pattern=(r"^(?:UBND|ỦY BAN NHÂN DÂN)\s+\S" if body=="UBND"
             else r"^(?:HĐND|HDND|HỘI ĐỒNG NHÂN DÂN)\s+\S")
    return bool(body and re.match(pattern,name,re.I))


def catalogue_local_issuer(title, number, doc_type, evidence):
    """Catalogue title and slug must agree on the locality of the OWN number.

    This is catalogue metadata, not independent signed-header evidence.
    Never infer locality from the subject, cited authority, or a news URL.
    """
    row=evidence or {}
    number=normalize_document_number(number)
    if (row.get("catalog_number_evidence") is not True or row.get("detail_identity_conflict")
            or normalize_document_number(row.get("doc_number"))!=number
            or is_draft_title(title)):
        return ""
    series=re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?(QĐ|NQ|CT|KH|TB)-(UBND|HĐND|CTUBND)",number)
    if not series or document_type_from_number(number)!=doc_type or (series[2]=="CTUBND" and doc_type!="Quyết định"):
        return ""
    from .admin_routing import PROVINCES, fold
    try:
        p=urlsplit(row.get("source_url") or row.get("link") or "")
        if (p.scheme!="https" or p.hostname not in {"luatvietnam.vn","www.luatvietnam.vn"}
                or p.username or p.password or p.port not in (None,443) or p.query or p.fragment):
            return ""
        path=re.fullmatch(r"/[a-z0-9-]+/([a-z0-9-]+)-[1-9]\d*-d2\.html",p.path)
        if not path:
            return ""
    except (TypeError,ValueError):
        return ""
    def slug(value):
        return re.sub(r"[^a-z0-9]+","-",fold(value)).strip("-")
    own=re.match(r"^\s*"+re.escape(doc_type)+r"\s+(?:số\s*)?"+re.escape(number)+r"\s+",
                 clean_title(title),re.I)
    if not own:
        return ""
    tail=clean_title(title)[own.end():]
    prefix_slug=slug(doc_type+" "+number)+"-"
    if not path[1].startswith(prefix_slug):
        return ""
    body=series[2]
    body_label=(r"Chủ tịch\s+(?:UBND|Ủy ban nhân dân)" if body=="CTUBND" else
                r"(?:UBND|Ủy ban nhân dân)" if body=="UBND" else r"(?:HĐND|Hội đồng nhân dân)")
    named=re.match(r"của\s+"+body_label+r"\s+(tỉnh|thành phố)\s+",tail,re.I)
    # Own-number catalogue plans with a matching province slug establish
    # catalogue-level issuer metadata just like decisions. Admission is
    # separate: generic local rollout is still excluded by the policy gate,
    # and the social-housing exception remains subject/date scoped.
    level_hint=named[1].casefold() if named else ""
    if named:
        tail=tail[named.end():]
    lower=tail.casefold()
    cities={"Hà Nội","TP.HCM","Hải Phòng","Huế","Đà Nẵng","Cần Thơ"}
    aliases={name:name for name in PROVINCES.values()}
    aliases.update({"Hồ Chí Minh":"TP.HCM","TP. Hồ Chí Minh":"TP.HCM"})
    for name,province in sorted(aliases.items(),key=lambda pair:len(pair[0]),reverse=True):
        level="thành phố" if province in cities else "tỉnh"
        if level_hint and level_hint!=level:
            continue
        if not lower.startswith(name.casefold()):
            continue
        boundary=lower[len(name):len(name)+1]
        if boundary and not (boundary.isspace() or boundary in ",;:."):
            continue
        slugs={slug(name),slug(province)}
        if province=="TP.HCM":
            slugs.update({"tp-hcm","tp-ho-chi-minh","ho-chi-minh"})
        if not any(path[1].startswith(prefix_slug+part+"-") for part in slugs):
            continue
        display="Hồ Chí Minh" if province=="TP.HCM" else province
        authority="Chủ tịch UBND" if body=="CTUBND" else body
        return f"{authority} {level} {display}"
    return ""



def scoped_department_issuer(title,number,doc_type,evidence):
    """Explicit own-number department metadata on two observed public routes.

    Neither a commune posting a provincial dispatch nor a catalogue subject
    mentioning a city is itself proof of the issuing department.
    """
    row=evidence or {}
    number=normalize_document_number(number)
    if row.get("detail_identity_conflict") or is_draft_title(title):
        return ""
    if row.get("doc_number") and normalize_document_number(row["doc_number"])!=number:
        return ""
    try:
        p=urlsplit(row.get("source_url") or row.get("link") or "")
        if (p.scheme!="https" or p.username or p.password or p.port not in (None,443)
                or p.query or p.fragment):
            return ""
    except (TypeError,ValueError):
        return ""
    text=clean_title(title)
    construction=re.fullmatch(r"(\d{1,7})/QĐ-SXD",number)
    if (construction and doc_type=="Quyết định" and row.get("catalog_number_evidence") is True
            and p.hostname in {"luatvietnam.vn","www.luatvietnam.vn"}):
        route=re.fullmatch(r"/xay-dung/quyet-dinh-"+construction[1]+r"-qd-sxd-hai-phong-(20\d{2})-[a-z0-9-]+-[1-9]\d*-d2\.html",p.path)
        day=parse_date(row.get("issue_date"))
        if (route and (not day or day.year==int(route[1]))
                and re.match(r"^Quyết định\s+(?:số\s*)?"+re.escape(number)+r"\s+của\s+Sở Xây dựng thành phố Hải Phòng\s+về việc\b",text,re.I)):
            return "Sở Xây dựng thành phố Hải Phòng"
    health=re.fullmatch(r"(\d{1,7})/SYT-NVD",number)
    if health and doc_type=="Công văn" and p.hostname=="thankhe.hungyen.gov.vn":
        own=re.match(r"^Công văn\s+(?:số\s*)?"+re.escape(number)+r"\s+ngày\s+(\d{2}/\d{2}/20\d{2})\s+của\s+Sở Y tế tỉnh Hưng Yên\s+về việc\b",text,re.I)
        if (own and parse_date(own[1]) and re.fullmatch(r"/cong-van-so-"+health[1]+r"syt-nvd-ngay-"+own[1].replace("/","")+r"-cua-so-y-te-tinh-hung-yen-ve-viec-[a-z0-9-]+-c[1-9]\d*\.html",p.path)):
            return "Sở Y tế tỉnh Hưng Yên"
    return ""


def education_dispatch_catalogue_issuer(title, number, doc_type, evidence):
    """Own SGDĐT-QLCL dispatch: direct catalogue title and province slug.

    The two observed shapes are explicit HCM authority and the Hưng Yên
    shorthand in a third-exam announcement. Never use a province mentioned
    later in the subject, or treat the catalogue as signed-page evidence.
    """
    row=evidence or {}
    number=normalize_document_number(number)
    own=re.fullmatch(r"(\d{1,7})/SGDĐT-QLCL",number)
    if (not own or doc_type!="Công văn" or row.get("catalog_number_evidence") is not True
            or row.get("detail_identity_conflict") or normalize_document_number(row.get("doc_number"))!=number
            or is_draft_title(title)):
        return ""
    prefix=r"^\s*Công văn\s+(?:số\s*)?"+re.escape(number)+r"\s+"
    tail=re.match(prefix+r"(.*)",clean_title(title),re.I)
    if not tail:
        return ""
    try:
        u=urlsplit(row.get("source_url") or row.get("link") or "")
        if (u.scheme!="https" or u.hostname not in {"luatvietnam.vn","www.luatvietnam.vn"}
                or u.username or u.password or u.port not in (None,443) or u.query or u.fragment):
            return ""
        route=re.fullmatch(r"/giao-duc/cong-van-"+own[1]+r"-sgddt-qlcl-(tp-hcm|hung-yen)-(?:((?:20)\d{2})-)?[a-z0-9-]+-[1-9]\d*-d2\.html",u.path)
        if not route:
            return ""
        day=parse_date(row.get("issue_date"))
        if route[2] and day and int(route[2])!=day.year:
            return ""
    except (TypeError,ValueError):
        return ""
    subject=tail[1]
    if not re.search(r"\bmôn thi thứ ba\b",subject,re.I) or not re.search(r"\btuyển sinh\b",subject,re.I):
        return ""
    if route[1]=="tp-hcm" and re.match(r"của\s+Sở Giáo dục và Đào tạo Thành phố Hồ Chí Minh\s+về\s+",subject,re.I):
        return "Sở Giáo dục và Đào tạo thành phố Hồ Chí Minh"
    if route[1]=="hung-yen" and re.match(r"(?:của\s+Sở Giáo dục và Đào tạo tỉnh\s+)?Hưng Yên\s+(?:thông báo|về việc thông báo)\b",subject,re.I):
        return "Sở Giáo dục và Đào tạo tỉnh Hưng Yên"
    return ""


def tax_dispatch_catalogue_issuer(title, number, doc_type, evidence):
    """Own CĐ-CT or CT-PC with a national tax issuer on an exact d6 route.

    CT is ambiguous. Never map it globally to Cục Thuế or infer a
    national issuer from a local tax authority mentioned in a subject.
    """
    row=evidence or {}
    number=normalize_document_number(number)
    series={"Công điện":(r"C[ĐD]-CT","cong-dien","cd-ct"),
            "Công văn":(r"CT-PC","cong-van","ct-pc")}.get(doc_type)
    if not series:
        return ""
    match=re.fullmatch(r"(\d{1,7})/"+series[0],number)
    if (not match or row.get("detail_identity_conflict")
            or normalize_document_number(row.get("doc_number"))!=number or is_draft_title(title)):
        return ""
    named=re.match(r"^\s*"+re.escape(doc_type)+r"\s+(?:số\s*)?"+re.escape(number)
        +r"(?:\s+(20\d{2}))?\s+của\s+Cục Thuế\s+(?:triển khai|về việc|hướng dẫn|chỉ đạo|thực hiện)\b",clean_title(title),re.I)
    if not named:
        return ""
    try:
        p=urlsplit(row.get("source_url") or row.get("link") or "")
        if (p.scheme!="https" or p.hostname not in {"luatvietnam.vn","www.luatvietnam.vn"}
                or p.username or p.password or p.port not in (None,443) or p.query or p.fragment):
            return ""
        subject_slug=(r"(?:trien-khai|ve-viec|huong-dan|chi-dao|thuc-hien|ve-trien-khai)"
                      if doc_type=="Công văn" else r"(?:trien-khai|ve-viec|huong-dan|chi-dao|thuc-hien)")
        route=re.fullmatch(r"/thue/"+series[1]+"-"+match[1]+"-"+series[2]+r"-(20\d{2})-cua-cuc-thue-"+subject_slug+r"-[a-z0-9-]+-[1-9]\d*-d6\.html",p.path)
        day=parse_date(row.get("issue_date"))
        if not route or (named[1] and named[1]!=route[1]) or (day and day.year!=int(route[1])):
            return ""
    except (TypeError,ValueError):
        return ""
    return "Cục Thuế"


def government_resolution_detail_key(url):
    """Strict public Government detail route; comparison only, never a fetch hint."""
    try:
        p=urlsplit(str(url or ""))
        pairs=parse_qsl(p.query,keep_blank_values=True)
        q=dict(pairs)
        if (p.scheme=="https" and p.hostname in {"chinhphu.vn","vanban.chinhphu.vn"}
                and not p.username and not p.password and p.port in (None,443)
                and p.path=="/" and not p.fragment and len(pairs)==len(q)
                and set(q)<={"pageid","docid","classid","orggroupid","mode","maxresults"}
                and q.get("pageid")=="27160" and re.fullmatch(r"[1-9]\d*",q.get("docid",""))):
            return q["docid"]
    except ValueError:
        pass
    return ""


def government_local_consolidated_number(number):
    return bool(re.fullmatch(r"\d{1,7}/20\d{2}/VBHN-(?:QĐ-UBND|NQ-HĐND)",normalize_document_number(number)))


def government_local_collective_number(number):
    """Own ordinary provincial decision/resolution series, never a central issuer."""
    return bool(re.fullmatch(r"\d{1,7}/(?:20\d{2}/)?(?:QĐ-UBND|NQ-HĐND)",normalize_document_number(number)))


def government_local_consolidated_issuer(number,agency):
    """Explicit labelled provincial body, never infer it from a subject."""
    if not (government_local_consolidated_number(number) or government_local_collective_number(number)):
        return ""
    from .admin_routing import PROVINCES
    body=normalize_document_number(number).rsplit("-",1)[-1]
    label=r"(?:UBND|Ủy ban nhân dân)" if body=="UBND" else r"(?:HĐND|Hội đồng nhân dân)"
    m=re.fullmatch(label+r"\s+(tỉnh|thành phố|TP\.?)\s+(.+)",clean_title(agency),re.I)
    if not m:
        return ""
    aliases={v.casefold():v for v in PROVINCES.values()}|{"hồ chí minh":"TP.HCM"}
    province=aliases.get(m[2].casefold())
    cities={"Hà Nội","TP.HCM","Hải Phòng","Huế","Đà Nẵng","Cần Thơ"}
    if not province or (m[1].casefold()=="tỉnh")!=(province not in cities):
        return ""
    level="thành phố" if province in cities else "tỉnh"
    return f"{body} {level} "+("Hồ Chí Minh" if province=="TP.HCM" else province)


def government_number_only_title(title,number,link):
    """Number-only Government catalogue/file labels cannot prove relevance."""
    own=normalize_document_number(number)
    consolidated=government_local_consolidated_number(own) or bool(re.fullmatch(r"\d{1,7}/20\d{2}/VBHN-(?:(?:TT|NĐ)-[A-ZĐ0-9]+|LQ-VPQH)",own)
                      and issuer_from_document_number(own))
    if not (consolidated or government_local_collective_number(own) or government_issued_series(own) or re.fullmatch(r"\d{1,7}/20\d{2}/(?:TT-[A-ZĐ0-9-]+|NĐ-CP)",own)):
        return False
    if not government_resolution_detail_key(link):
        try:
            p=urlsplit(str(link or ""))
            if (p.scheme!="https" or p.hostname!="datafiles.chinhphu.vn"
                    or p.username or p.password or p.port not in (None,443) or p.query or p.fragment
                    or not re.fullmatch(r"/cpp/files/vbpq/20\d{2}/\d{2}/[^/]+\.pdf",p.path,re.I)):
                return False
        except ValueError:
            return False
    kind=document_type_from_number(own)
    text=clean_title(title)
    if kind and text.casefold()==kind.casefold():
        return True  # Generic type label is not an own substantive subject.
    if kind:
        text=re.sub(r"^"+re.escape(kind)+r"\s+","",text,flags=re.I)
    text=re.sub(r"^số\s*[:：]?\s*","",text,flags=re.I)
    text=re.sub(r"\s*([/-])\s*",r"\1",text).strip(" :.-–")
    if consolidated:
        # The actual consolidated catalogue's number anchor embeds the
        # issue date. A date is not a subject or a verification of that date.
        dated=re.fullmatch(re.escape(own)+r"\s+(\d{1,2}/\d{1,2}/20\d{2})",text,re.I)
        if dated:
            return True
    return text.casefold()==own.casefold()


def government_resolution_catalogue_status(title,number,doc_type,evidence,issue_date=None):
    """A provincial posting of a Government detail URL is not its issuer.

    Require own number/date for year-qualified NQ-CP. Also hold exact direct
    Government circular/decree URLs when their own number is missing or only
    cited. A publication timestamp alone must not create an unidentified row.
    """
    row=evidence or {}
    number=normalize_document_number(number)
    from .central_public_detail import pending as central_detail_pending
    if central_detail_pending(title,number,doc_type,row):
        return "pending"
    if government_number_only_title(title,number,row.get("source_url") or row.get("link")):
        return "pending"
    if government_local_consolidated_number(number) and government_resolution_detail_key(row.get("source_url") or row.get("link")):
        day=parse_date(issue_date or row.get("issue_date") or row.get("verified_date"))
        if (row.get("detail_identity_conflict") or row.get("date_conflict")
                or normalize_document_number(row.get("doc_number"))!=number
                or not day or day.year!=int(number.split("/")[1])
                or not government_local_consolidated_issuer(number,row.get("agency",""))
                or not all(row.get(k) is True for k in ("structured_number_evidence","structured_issue_date_evidence",
                       "structured_agency_evidence","government_catalogue_detail_evidence"))):
            return "pending"
    link=row.get("source_url") or row.get("link")
    if (re.fullmatch(r"\d{1,7}/CT-TTG",number) and doc_type=="Chỉ thị"
            and government_resolution_detail_key(link)):
        # Bare serial recurs annually; the official own number and dated
        # catalogue/header must establish authority, not the publisher label.
        return "verified" if verified_issued_central_document(title,row,number,doc_type) else "pending"
    if government_local_collective_number(number) and government_resolution_detail_key(link):
        day=parse_date(issue_date or row.get("issue_date") or row.get("verified_date"))
        own_year=re.search(r"/(20\d{2})/",number)
        if (row.get("detail_identity_conflict") or row.get("date_conflict")
                or normalize_document_number(row.get("doc_number"))!=number or not day
                or (own_year and day.year!=int(own_year[1]))
                or not government_local_consolidated_issuer(number,row.get("agency",""))
                or not ((row.get("header_evidence") and row.get("date_source")=="document_first_page")
                        or all(row.get(k) is True for k in ("structured_number_evidence","structured_issue_date_evidence",
                                                         "structured_agency_evidence","government_catalogue_detail_evidence")))):
            return "pending"
    if government_local_consolidated_number(number):
        try:
            target=urlsplit(link or "")
            direct=(target.scheme=="https" and target.hostname=="datafiles.chinhphu.vn"
                    and not target.username and not target.password and target.port in (None,443)
                    and not target.query and not target.fragment
                    and re.fullmatch(r"/cpp/files/vbpq/20\d{2}/\d{2}/[^/]+\.pdf",target.path,re.I))
        except ValueError:
            direct=False
        if direct and (not government_local_consolidated_issuer(number,row.get("agency",""))
                       or not row.get("header_evidence") or row.get("date_source")!="document_first_page"):
            return "pending"
    # Subject-only Government circular/decree links sometimes reach the
    # generic listing parser without their own number. A posting date or a
    # cited older circular is not enough to create a blank-number main row.
    # Keep valid existing numbered collection behaviour unchanged.
    if (doc_type in {"Thông tư","Nghị định"}
            and government_resolution_detail_key(row.get("source_url") or row.get("link"))
            and not is_draft_title(title,row,number,doc_type)
            and (not re.fullmatch(r"\d{1,7}/20\d{2}/"+(r"TT-[A-ZĐ0-9-]+" if doc_type=="Thông tư" else r"NĐ-CP"),number)
                 or government_subject_only_citation(title,number,row))):
        return "pending"
    m=re.fullmatch(r"\d{1,7}/(20\d{2})/NQ-CP",number)
    if (not m or doc_type!="Nghị quyết" or is_draft_title(title,row,number,doc_type)
            or not government_resolution_detail_key(row.get("source_url") or row.get("link"))):
        return ""
    day=parse_date(issue_date or row.get("issue_date") or row.get("verified_date"))
    issuer=clean_title(row.get("agency")).casefold()
    if (row.get("detail_identity_conflict") or row.get("date_conflict")
            or normalize_document_number(row.get("doc_number"))!=number
            or not day or day.year!=int(m[1])):
        return "pending"
    header=has_verified_original_attachment(row) and row.get("date_source")=="document_first_page"
    structured=(row.get("structured_number_evidence") is True
                and row.get("structured_issue_date_evidence") is True)
    if header and issuer=="chính phủ":
        return "verified"
    if structured and ((row.get("government_catalogue_detail_evidence") is True
                        and row.get("structured_agency_evidence") is True and issuer=="chính phủ")
                       or (row.get("government_catalogue_origin") is True
                           and (not row.get("structured_agency_evidence") or issuer=="chính phủ"))):
        return "verified"
    return "pending"


def _government_catalogue_own_number(number, doc_type, evidence):
    # Exact Government detail routes may list only a subject, not the
    # document's own number in its title. The labelled number/date pair
    # establishes the bare QĐ-TTg or year-qualified consolidated series.
    # Do not infer the consolidating ministry from a cited underlying text.
    row=evidence or {}
    bare=bool(re.fullmatch(r"\d{1,7}/QĐ-TTG",number) and doc_type=="Quyết định")
    consolidated=re.fullmatch(r"\d{1,7}/(20\d{2})/VBHN-(?:(?:TT|NĐ)-[A-ZĐ0-9]+|LQ-VPQH)",number)
    day=parse_date(row.get("issue_date"))
    consolidated=bool(consolidated and doc_type=="Văn bản hợp nhất" and day
                      and day.year==int(consolidated[1]))
    if (not (bare or consolidated)
            or row.get("detail_identity_conflict")
            or row.get("structured_number_evidence") is not True
            or row.get("structured_issue_date_evidence") is not True
            or normalize_document_number(row.get("doc_number"))!=number
            or not day):
        return False
    try:
        p=urlsplit(row.get("source_url") or row.get("link") or "")
        fields=parse_qsl(p.query,keep_blank_values=True)
        query=dict(fields)
        return bool(p.scheme=="https" and p.hostname in {"chinhphu.vn","vanban.chinhphu.vn"}
            and not p.username and not p.password and p.port in (None,443) and p.path=="/"
            and not p.fragment and len(fields)==len(query) and query.get("pageid")=="27160"
            and re.fullmatch(r"[1-9]\d*",query.get("docid","")))
    except (TypeError,ValueError):
        return False


def resolve_document_agency(title, number, doc_type, reported_agency="", source_name="", evidence=None):
    """Prefer a known central issuer only for evidence of the document's OWN number.

    The source name remains a fallback for historical/local records; it is
    explicitly labelled as unverified rather than asserted to be an issuer.
    """
    evidence=evidence or {}
    number=normalize_document_number(number)
    kind,own=extract_doc_info(title)
    own=normalize_document_number(own)
    central=issuer_from_document_number(number)
    explicit=bool(kind==doc_type and own and own==number and re.match(
        r"^\s*"+re.escape(kind)+r"\s+(?:số\s*)?\d",clean_title(title),re.I))
    structured=bool((evidence.get("structured_number_evidence") and evidence.get("structured_issue_date_evidence"))
                    or (evidence.get("catalog_number_evidence") and evidence.get("issue_date") and own==number and kind==doc_type))
    header=evidence.get("date_source")=="document_first_page" or evidence.get("header_evidence") is True
    if (header and evidence.get("local_organizer_masthead") is True
            and local_organizer_decision(number,reported_agency)):
        return clean_title(reported_agency),"document_header_organizer"
    strong_series=bool(re.fullmatch(r"\d+/20\d{2}/(?:NĐ-CP|TT-[A-ZĐ0-9-]+|NQ-(?:CP|QH\d+|UBTVQH\d+)|QH\d+)",number))
    if (central and not is_draft_title(title,evidence,number,doc_type) and (header or explicit or (structured and strong_series) or _government_catalogue_own_number(number,doc_type,evidence) or verified_issued_central_document(title,evidence,number,doc_type))):
        return central, "document_number"
    # The /TW series is shared by several Party authorities. A posting
    # portal is not the issuer. Only an immediate own-number authority
    # label can improve unstructured metadata; never override labelled
    # detail/header evidence or infer an authority cited later in a subject.
    if (explicit and doc_type=="Kết luận" and re.fullmatch(r"\d+-KL/TW",number)
            and not is_draft_title(title) and not (header or evidence.get("structured_agency_evidence"))):
        own_issuer=re.match(r"^\s*Kết luận\s+(?:số\s*)?"+re.escape(number)
            +r"(?:\s*,?\s+ngày\s+\d{1,2}/\d{1,2}/20\d{2})?\s+của\s+"
             r"(Bộ Chính trị|Ban Bí thư|Ban Chấp hành Trung ương)(?![\w-])",clean_title(title),re.I)
        if own_issuer:
            issuer=next(name for name in ("Bộ Chính trị","Ban Bí thư","Ban Chấp hành Trung ương")
                        if name.casefold()==own_issuer[1].casefold())
            return issuer,"explicit_title_issuer"
    # Exact own Party decision series: only an immediate named authority
    # can improve an unstructured publisher label. Never infer it from a
    # cited decision or replace conflicting labelled detail/header evidence.
    if (explicit and doc_type=="Quyết định" and re.fullmatch(r"\d+-(?:QĐ|QD)/BTCTW",number)
            and not is_draft_title(title,evidence,number,doc_type)
            and not (header or evidence.get("structured_agency_evidence"))
            and (not clean_title(reported_agency) or clean_title(reported_agency).casefold().startswith("luatvietnam"))):
        own_issuer=re.match(r"^\s*Quyết định\s+(?:số\s*)?"+re.escape(number)
                           +r"(?:\s*,?\s+ngày\s+\d{1,2}/\d{1,2}/20\d{2})?\s+của\s+"
                           r"Ban Tổ chức (?:Ban Chấp hành )?Trung ương(?![\w-])",clean_title(title),re.I)
        if own_issuer:
            return "Ban Tổ chức Trung ương","explicit_title_issuer"
    # TTPVHCC is a local series shared by different provinces. Use only the
    # explicit named issuing body immediately after the instrument's OWN
    # number; never infer Hanoi from a place mentioned later in the subject.
    if (explicit and not is_draft_title(title) and doc_type=="Quyết định"
            and re.fullmatch(r"\d+/(?:20\d{2}/)?QĐ-TTPVHCC",number)
            and not (header and clean_title(reported_agency))):
        issuer_prefix=(r"^\s*Quyết định\s+(?:số\s*[:：]?\s*)?"
                      +re.escape(number)+r"(?:\s+20\d{2})?\s+của\s+"
                      r"Trung tâm Phục vụ hành chính công Thành phố Hà Nội(?![\w-])")
        if re.match(issuer_prefix,clean_title(title),re.I):
            return "Trung tâm Phục vụ hành chính công Thành phố Hà Nội", "explicit_title_issuer"
    # Only an explicitly named provincial issuing body can replace an aggregator
    # label. Do not infer authority from a province merely mentioned in the subject.
    if (explicit and not (header or evidence.get("structured_agency_evidence"))
            and re.search(r"/(?:20\d{2}/)?(?:QĐ|NQ|CT|KH|TB)-(?:UBND|HĐND)$",number)):
        from .admin_routing import PROVINCES
        match=re.match(r"^\s*"+re.escape(doc_type)+r"\s+(?:số\s*)?"+re.escape(number)
            +r"(?:\s+ngày\s+\d{1,2}/\d{1,2}/20\d{2})?\s+của\s+(UBND|Ủy ban nhân dân|HĐND|Hội đồng nhân dân)\s+(tỉnh|thành phố)\s+",
            clean_title(title),re.I)
        if match:
            body="UBND" if match.group(1).casefold() in {"ubnd","ủy ban nhân dân"} else "HĐND"
            tail=clean_title(title)[match.end():].casefold()
            if number.endswith("-"+body):
                for province in sorted(PROVINCES.values(),key=len,reverse=True):
                    if tail.startswith(province.casefold()) and not re.match(r"[\w-]",tail[len(province):]):
                        return f"{body} {match.group(2).casefold()} {province}", "explicit_title_issuer"
    reported=clean_title(reported_agency)
    if not (header or evidence.get("structured_agency_evidence")) and (not reported or reported.casefold().startswith("luatvietnam")):
        catalogue_issuer=catalogue_local_issuer(title,number,doc_type,evidence) or tax_dispatch_catalogue_issuer(title,number,doc_type,evidence) or education_dispatch_catalogue_issuer(title,number,doc_type,evidence)
        if catalogue_issuer:
            return catalogue_issuer,"catalogue_title_slug"
    if not (header or evidence.get("structured_agency_evidence")) and (
            not reported or reported.casefold().startswith("luatvietnam")
            or reported.casefold().startswith("thanh khê - chính sách pháp luật")):
        department=scoped_department_issuer(title,number,doc_type,evidence)
        if department:
            return department,"explicit_title_issuer"
    if local_dispatch_body(number) and explicit and not header:
        from .admin_routing import PROVINCES
        # Only a named body immediately following the own dispatch number.
        # Exact title authority is evidence; a province in the later subject is not.
        aliases=set(PROVINCES.values())|{"Hồ Chí Minh"}
        prefix=r"^\s*Công văn\s+(?:số\s*)?"+re.escape(number)+r"(?:\s+20\d{2})?\s+của\s+"
        for province in sorted(aliases,key=len,reverse=True):
            match=re.match(prefix+r"(UBND|Ủy ban nhân dân|HĐND|Hội đồng nhân dân)\s+(tỉnh|thành phố)\s+"+re.escape(province)+r"(?![\w-])",clean_title(title),re.I)
            if match:
                body="UBND" if match[1].casefold() in {"ubnd","ủy ban nhân dân"} else "HĐND"
                if body==local_dispatch_body(number):
                    return f"{body} {match[2].casefold()} {province}", "explicit_title_issuer"
    # The own local dispatch series cannot be issued by a cited ministry.
    # Do not guess a locality from a posting portal or implementation title.
    if local_dispatch_body(number) and not local_dispatch_agency_matches(number,reported):
        return "", "local_dispatch_issuer_unverified"
    if header and reported:
        return reported,"document_header"
    if reported and evidence.get("structured_number_evidence") and evidence.get("structured_agency_evidence"):
        return reported,"detail_attributes"
    if reported:
        return reported,"unverified_source_or_agency"
    return clean_title(source_name),"unverified_source_or_agency"


def make_fingerprint(doc_number,title):
    """Stable compact fingerprint; never used alone when an official number exists."""
    import hashlib
    number=str(doc_number or "").strip().upper()
    normalized=re.sub(r"[^0-9a-zA-ZÀ-ỹ]+"," ",clean_title(title).casefold()).strip()
    raw=(number+"|"+normalized[:240]).encode("utf-8")
    return hashlib.sha256(raw).hexdigest()


