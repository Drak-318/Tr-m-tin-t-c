# Đồng Nai: official article wrapper / verified decision PDF audit, 28 December 2026

The morning full scan produced six real Sheet rows, including a blank-number
HTML wrapper for Decision 5037/QĐ-UBND, whose original PDF had already been
delivered in the previous scan. Immutable runtime replay showed the same
exact parent association on three decisions; all six historical rows stay
untouched.

Public evidence obtained independently on 28 December:

| Exact official detail ID | Own original PDF header | PDF size/pages/SHA-256 |
|---|---|---|
| 65524 | 5037/QĐ-UBND, UBND Thành phố Đồng Nai, 26/12/2026 | 1,488,419 / 4 / 3c3e1484fee4a092fe41402abe2505c07dc79abfd90666bfc47504d5149ffdb7 |
| 65442 | 4907/QĐ-UBND, UBND Thành phố Đồng Nai, 21/12/2026 | 986,430 / 2 / c1a22e1195c53015e1bb9e4f281c015f83056385f1fd03fa4b1f2b8239d1f723 |
| 65124 | 4298/QĐ-UBND, UBND Thành phố Đồng Nai, 03/12/2026 | 824,270 / 2 / 6b401eadd5d32b509b652f82287b5dfeefcc4fdff50895a43dfc5d8d5ad426a5 |

All three official article responses and original PDF downloads returned
HTTP 200 with exactly the linked original. Detail 65124 also links the
[separate appendix](https://dongnai.gov.vn/uploads/binhphuoc/news/2026_12/155_phu_luc.pdf)
(658,525 bytes, one page, SHA-256
8e56f451618eef9ecd433cd1bfdb0d3e64ab03b90f343ed3a5b43f7b8d4209ac):
its printed heading says it accompanies 4298/QĐ-UBND; it is not a second
standalone decision.

Restrict the forward wrapper check to the exact official Đồng Nai
`/vi/news/Tin-chi-dao-dieu-hanh/<slug>-<id>.html` route and exact parent
association attached by the existing verified-file pipeline. Require a
first-page-proven numbered Decision PDF from the scoped public uploads
path, explicit printed issuer, exact normalized full subject (only known
repeated issuer masthead removed), same type, no conflicting own issue
date, and only one distinct verified original. A conflicting number or
another verified original anywhere leaves the wrapper unblocked for review.
No global title alias, no deletion or update of historic Sheets/seen keys;
article recheck, attachment discovery and separate appendix handling stay
in place. The immutable actual state replay returned these three pairs;
acceptance is a forward-protection test, not a claim that the old pairs
have been repaired.
