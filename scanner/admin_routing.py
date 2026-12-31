"""Route source work by administrative ownership, independently of document scope."""
import re
import unicodedata
from collections import defaultdict,deque
from urllib.parse import urlsplit

# Explicit locality tokens; unknown or historical portal names remain reviewable.
PROVINCES=dict(zip(
    "hanoi hochiminhcity haiphong hue danang cantho angiang bacninh caobang camau daklak dienbien dongnai dongthap gialai hatinh hungyen khanhhoa laichau lamdong langson laocai nghean ninhbinh phutho quangngai quangninh quangtri sonla tayninh thanhhoa thainguyen tuyenquang vinhlong".split(),
    "Hà Nội|TP.HCM|Hải Phòng|Huế|Đà Nẵng|Cần Thơ|An Giang|Bắc Ninh|Cao Bằng|Cà Mau|Đắk Lắk|Điện Biên|Đồng Nai|Đồng Tháp|Gia Lai|Hà Tĩnh|Hưng Yên|Khánh Hòa|Lai Châu|Lâm Đồng|Lạng Sơn|Lào Cai|Nghệ An|Ninh Bình|Phú Thọ|Quảng Ngãi|Quảng Ninh|Quảng Trị|Sơn La|Tây Ninh|Thanh Hóa|Thái Nguyên|Tuyên Quang|Vĩnh Long".split("|")
))
def fold(value):
    return "".join(c for c in unicodedata.normalize("NFD",str(value).casefold().replace("đ","d")) if unicodedata.category(c)!="Mn")

def source_route(source):
    host=(urlsplit(source.get("url","")).hostname or "").lower()
    name=fold(source.get("name",""))
    group=fold(source.get("group",""))
    parts=host.split(".")
    province=next((label for key,label in PROVINCES.items() if key in parts),"")
    if not province:
        province=next((label for label in PROVINCES.values() if re.search(r"(?<!\w)"+re.escape(fold(label))+r"(?!\w)",name)),"")
    if host=="news.google.com":
        if "luatvietnam" in name: return "Pháp lý/LuatVietnam"
        if "thu vien phap luat" in name: return "Pháp lý/TVPL"
        return "Tìm kiếm bổ sung/RSS"
    if "luatvietnam.vn" in host: return "Pháp lý/LuatVietnam"
    if "thuvienphapluat.vn" in host: return "Pháp lý/TVPL"
    if host.endswith(("dangcongsan.vn","dcs.vn")) or "van ban dang" in group:
        return "Cơ quan Đảng/"+(province or "Trung ương")
    if host == "thcsnguyenhuetanphu.hcm.edu.vn":
        return "Địa phương/TP.HCM/Giáo dục"
    if host == "ththanhxuantrung.hanoi.edu.vn":
        return "Địa phương/Hà Nội/Giáo dục"
    if host == "sonla.gdt.gov.vn":
        return "Địa phương/Sơn La/Thuế"
    if province:
        if re.match(r"^(?:ubnd\s+)?(?:xa|phuong|dac khu)\b",name) or "xa " in name or "phuong " in name:
            unit="Cấp xã"
        elif "hdnd" in name or "hoi dong nhan dan" in name or parts[0]=="hdnd": unit="HĐND"
        elif "cong an" in name or parts[0]=="congan": unit="Công an"
        elif re.match(r"^(?:so |phong |chi cuc |bhxh |lien doan )",name) or parts[0] in {"snv","stp","stc","syt","sxd","sgddt","snnmt","sonnmt","soyte"}: unit="Cơ quan chuyên môn"
        else: unit="UBND và cổng tỉnh"
        return "Địa phương/"+province+"/"+unit
    if "toaan.gov.vn" in host or "vien kiem sat" in name or "vksnd" in host: return "Tư pháp/Tòa án và Kiểm sát"
    if host.endswith("sav.gov.vn") or "kiem toan nha nuoc" in name: return "Kiểm toán nhà nước"
    if "thanh tra" in name or "thanhtra.gov.vn" in host: return "Bộ và cơ quan ngang bộ/Thanh tra"
    if host.endswith("sbv.gov.vn"): return "Bộ và cơ quan ngang bộ/Ngân hàng Nhà nước"
    if host.endswith(("chinhphu.vn","quochoi.vn")): return "Chính phủ và Quốc hội"
    if host.endswith(("vbpl.vn","phapluat.gov.vn")) or "co so du lieu quoc gia" in name: return "Cơ sở dữ liệu pháp luật"
    if re.match(r"^(bo |cuc |uy ban |bao hiem xa hoi )",name) or host.endswith(".gov.vn"):
        return "Bộ và cơ quan ngang bộ"
    if group in {"dia phuong","van ban dia phuong","cong an"}: return "Địa phương/Chờ xác minh/Cơ quan"
    return "Nguồn khác"

def assign_sources(sources):
    """Every existing URL is retained; grouping controls job ownership, not eligibility."""
    queues=defaultdict(deque)
    for source in sources:
        row={**source,"owner_group":source_route(source)}
        queues[row["owner_group"]].append(row)
    # Rotate broad owners, then subgroup; avoid submitting one province as a block.
    while queues:
        for key in list(queues):
            yield queues[key].popleft()
            if not queues[key]: del queues[key]

