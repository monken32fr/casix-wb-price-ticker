Public ticker: schedules repository_dispatch into private price-policy repos.
Needed because GitHub Free often skips schedule on private repos.

Dispatches every ~3h to:
  - monken32fr/casix-wb-price-policy
  - monken32fr/pixie-goose-wb-price-policy

Secret: DISPATCH_TOKEN (PAT with repo scope on those private repos)
