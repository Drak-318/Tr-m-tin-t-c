# Coverage audit – 25 December 2026 (06:00 ICT)

The full scanner run [51636073039](https://github.com/Drak-318/Tr-m-tin-t-c/actions/runs/51636073039)
observed 309 references and reported 8 raw gaps, all without a single observed
own issue date. These are observations, not necessarily omitted recent documents.

Five year-qualified references have independently checked official Government
catalogue dates, older than 60 days. Their exact references, dates and catalogue
URLs are recorded in coverage_historical_audits.json. This evidence is only
for the supplemental coverage report; it does not mark delivery, change queue
state or authorize exclusion of a conflicting current issue date.

The three bare dispatch references were seen at the Ninh Bình HĐND replies
catalogue. Public metadata places similarly referenced documents in August:
- [5922/BYT-VPB](https://luatvietnam.vn/lao-dong/cong-van-5922-byt-vpb-2026-tra-loi-kien-nghi-cu-tri-ninh-binh-ve-tro-cap-huu-tri-xa-hoi-444300-d6.html), 07 August 2026.
- [5934/BTP-VP](https://hdnd.ninhbinh.gov.vn/doucument-detail/van-ban-tra-loi-cua-cac-bo-nganh-trung-uong), indexed official catalogue 03 August 2026 (live web read unavailable).
- [8797/BNV-CQĐP](https://luatvietnam.vn/co-cau-to-chuc/cong-van-8797-bnv-cqdp-bo-noi-vu-445251-d6.html), 12 August 2026.

A bare dispatch number can recur in another year. Do not globally exclude
these three without exact file/row and issue-date reconciliation. They remain
unresolved in the automated coverage audit. No actual new Sheet rows were
created by this audit.

## 07:00 ICT – first morning runtime audit

The first normal priority run (51682967720) and later priority run (51688672879) observed the same seven raw gaps, all with no single own issue date. Eight more year-qualified references (the seven priority gaps and 37/2026/NĐ-CP from the full scan) have exact official catalogue issue dates older than 60 days. The new entries are supplemental coverage evidence only.

The full run reported two independently observed bare numbers. The Government catalogue confirms [1685/QĐ-TTg](https://vanban.chinhphu.vn/?pageid=27160&docid=219346) dated 30 August 2026 (labour productivity plan), and [336/QĐ-TTg](https://vanban.chinhphu.vn/?pageid=27160&docid=217025) dated 25 February 2026 (student entrepreneurship program). The numbers have no year component; the observed RSS item needs exact context before excluding it. Neither is added to the global registry.

Actual morning receiver: version 15.17, durable FIFO queue cleared. The coverage report's exact ACK subset and local-memory subset are not the same as an actual independent Sheet readback. No PDF deliveries were reported; 99 numbered records remain including 10 conflicts. No data rows changed by this audit.

## 08:00 ICT – runtime investigation

PR #120's first priority run (51692023625) reported seven audited historical gaps and zero remaining in its observed sample; the full lane had 10 raw gaps, six verified historical and four unresolved. New bare reference 2493/QĐ-TTg is cited with a date of 18 December 2026 in [Đồng Tháp dispatch 17442/VPUBND-ĐTQH](https://dongthap.gov.vn/web/cong-thong-tin-dtp/chi-tiet?id=13073753). The live page exposed only its one-page signed dispatch; visually verified citation, not a copy of either original. Downloaded dispatch SHA-256 82b60b244382278adf892b85647f092523f540e33ba2cf287467dea196de8817, 364580 bytes. The Government catalogue [2492/QĐ-TTg](https://chinhphu.vn/?pageid=27160&docid=220734) has the same date and subject, and 2492 already exists in the actual main Sheet; 2493 does not. The number recurs in older years. Do not merge, exclude or export 2493 without its own original or exact official catalogue.

Morning independent PDF verification had not appeared among recent Actions runs, despite 89 pending records. The watchdog recovery is conservative: only between source-workflow attempts, in the operating window, at least 90 operating minutes since the latest independent workflow attempt, and when real pending items are due. It retains normal cron and the publisher's existing shared lock. It never treats workflow dispatch as delivery or deletes any records.
