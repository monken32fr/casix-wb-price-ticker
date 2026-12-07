Public ticker for WB price guards
=================================

Schedules every ~3h (GitHub Free skips cron on many private repos).

Jobs:
  1) tick_casix     → repository_dispatch into private casix-wb-price-policy
  2) pixie_policy   → runs Pixie Goose guard IN THIS public repo
                      (private pixie-goose-wb-price-policy Actions were stuck)

Secrets:
  DISPATCH_TOKEN      — PAT to dispatch casix private repo
  PIXIE_WB_API_TOKEN  — WB API token for кабинет «пикси гусь»

Pixie code: ./pixie-goose/
