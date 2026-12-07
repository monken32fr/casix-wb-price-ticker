Public ticker — CASIX + Пикси Гусь (secure layout)
=================================================

Cron ~каждые 3ч. Оба сторожа крутятся ЗДЕСЬ на public runners.

Почему public: на Free у private Actions часто очередь/startup_failure.
Секреты в Actions у форков недоступны; workflow_dispatch — только write-коллабораторы.

Secrets (только эти, без PAT):
  CASIX_WB_API_TOKEN
  PIXIE_WB_API_TOKEN

Код:
  ./casix/        — политика CASIX
  ./pixie-goose/  — политика Пикси

НЕТ checkout private-репо, НЕТ DISPATCH_TOKEN / GitHub PAT в этом workflow.
