Public ticker — CASIX WB + Пикси WB + Пикси Ozon
================================================

Cron ~каждые 3ч. Все сторожа на public runners.

Jobs:
  casix_policy       — CASIX Wildberries
  pixie_policy       — Пикси Гусь Wildberries
  pixie_ozon_policy  — Пикси Гусь Ozon (price=min_price из CSV)

Secrets:
  CASIX_WB_API_TOKEN
  PIXIE_WB_API_TOKEN
  PIXIE_OZON_CLIENT_ID
  PIXIE_OZON_API_KEY

Код:
  ./casix/
  ./pixie-goose/
  ./pixie-ozon/   (+ policy.csv)

Без GitHub PAT / без checkout private-репо.
