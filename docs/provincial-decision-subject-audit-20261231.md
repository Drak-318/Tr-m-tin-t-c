# Provincial decision subject boundary — actual 31 December audit

Actual Sheet observations: 1360/QĐ-UBND (Quảng Ngãi, received 31 December,
fingerprint 46165fe779887a70a343b28661eb115ddc92c711c14b9f29d59d88795a8031ef)
and 4258/QĐ-UBND (Ninh Bình, received earlier, fingerprint
c0a21d521e6d26f9a8bca335af71bb98766b5917fa2d970eb33be58f52ecdaf4)
both carry a duplicated uppercase provincial People's Committee name at the end
of the subject. The repeated name is the separate operative authority immediately
before the legal bases, not part of the heading subject.

Downloaded original public files:

* Quảng Ngãi: https://snn.quangngai.gov.vn/upload/2006768/20261231/b1071_Quyet_dinh_phe_duyet_Phuong_an_cham_diem_CSDL_dat_dai_cap_xa_signed_41e3d.pdf
  9 pages, 1,303,579 bytes, SHA256
  ae732a7a4a3b4ca168514ac5010fc8d3fb06c417a843dead48d30f4f9449a34e.
  Printed number 1360/QĐ-UBND, issue date 29 December 2026 (not the 31 December
  upload date), issuer ỦY BAN NHÂN DÂN TỈNH QUẢNG NGÃI.
* Ninh Bình: https://storage-vnportal.vnpt.vn/nbh-ubnd/2925/N%C4%83m%202026/Quy%E1%BA%BFt%20%C4%91%E1%BB%8Bnh/405.01.%20Ban%20ky.%20Quyet%20dinh.%20CNNV%20SYT.pdf
  2 pages, 605,746 bytes, SHA256
  591716a402afd4a165be1e72386f65138ddb92c48b5f446c59791477209fce75.
  Printed number 4258/QĐ-UBND, issue date 26 November 2026, issuer ỦY BAN NHÂN
  DÂN TỈNH NINH BÌNH.

Both previous subjects included the separate authority; new parser gets exact
subjects on both PDFs, with PyMuPDF and Poppler layout text agreeing (4/4 outputs,
2/2 distinct files). No OCR or filename inference. Require an own QĐ-UBND
formal heading, a unique printed provincial issuer before own serial, a separate
uppercase matching body label isolated by blank lines and immediately before
the first formal legal basis. Conflicting isolated provincial authority is not
accepted. Inline/lower-case authority mentions and non-isolated lines are not
removed; investment decisions and QĐ-CTUBND are outside this change.

Only old parsed headers with an uppercase matching provincial suffix are eligible
for one targeted re-read; the deep cache holds a parser-checked marker. The
deduplication identity of each actual row is unchanged; no old production row,
historical fingerprint or receipt modified, no new Sheet row created. Actual
metadata repair remains gated on the authorized receiver workflow.
