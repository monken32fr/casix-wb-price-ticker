Public ticker — оба магазина
============================

Cron каждые ~3ч + ручной workflow_dispatch.

Jobs (оба на public runners):
  casix_policy  — checkout private casix-wb-price-policy + run
  pixie_policy  — ./pixie-goose (Пикси Гусь)

Secrets:
  DISPATCH_TOKEN      — PAT (repo) для checkout private casix
  CASIX_WB_API_TOKEN  — токен WB CASIX
  PIXIE_WB_API_TOKEN  — токен WB «пикси гусь»

Private pixie-goose-wb-price-policy workflow отключён (Actions там ломались).
Источник правды по тикам: этот public repo.
