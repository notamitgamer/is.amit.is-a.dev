# is.amit.is-a.dev

"Is Amit a dev?" A public log of my GitHub activity. Only names and titles are stored, never file contents.

cron-job.org triggers the `Update activity` workflow, which runs `scripts/fetch.py` and deploys `site/` to GitHub Pages.

## Setup
1. Settings > Pages: set Source to **GitHub Actions** and the custom domain to `is.amit.is-a.dev`.
2. Add the DNS record for `is.amit` in is-a-dev/register (CNAME to `notamitgamer.github.io`).
3. Create a fine-grained token limited to this repo with **Actions: read and write**.
4. On cron-job.org, every 15 minutes:
   - `POST https://api.github.com/repos/notamitgamer/is.amit.is-a.dev/actions/workflows/update.yml/dispatches`
   - Headers: `Authorization: Bearer <token>`, `Accept: application/vnd.github+json`
   - Body: `{"ref":"main"}`
