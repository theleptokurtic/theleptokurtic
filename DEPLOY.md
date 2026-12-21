# Going live: GitHub → Cloudflare Pages → theleptokurtic.com → Colab

About 20 minutes, all in a web browser. You need a GitHub account and your Cloudflare account, which already holds the domain.

---

## Step 1: Put the code on GitHub

1. Sign in to github.com → **+** (top right) → **New repository**.
2. Repository name: `theleptokurtic`. Visibility: **Public** (Colab and open data need this). Leave "Add a README" **unticked**, then click **Create repository**.
3. On your computer, open a terminal in the `theleptokurtic` folder and run:
   ```bash
   git init -b main
   git add .
   git commit -m "The Leptokurtic v0.1"
   git remote add origin https://github.com/theleptokurtic/theleptokurtic.git
   git push -u origin main
   ```
   No terminal? Install **GitHub Desktop**, choose *File → Add local repository*, pick the folder, then **Publish repository** (untick "Keep this code private").
4. On GitHub, go to **Settings → Actions → General → Workflow permissions**, choose **Read and write permissions**, then **Save**. This lets the daily job commit new papers.
5. Optional, but improves results: **Settings → Secrets and variables → Actions**
   - *Secrets* tab: `LEPTO_CONTACT_EMAIL` = your email (polite contact for the paper APIs; a secret so it stays out of public logs)
   - *Secrets* tab: `OPENALEX_API_KEY` (if you have one)
   - For verified LLM extraction: variable `LEPTO_LLM_PROVIDER` = `anthropic`, secret `ANTHROPIC_API_KEY`
6. Run the first refresh now: **Actions → Daily refresh → Run workflow**. In 5–15 minutes it discovers papers, rebuilds the notebooks and commits them. After that it runs every day at 09:17 UTC by itself.

## Step 2: Publish the site with Cloudflare Pages

1. Cloudflare dashboard → **Workers & Pages** → **Create** → **Pages** → **Connect to Git** → authorise GitHub → choose `theleptokurtic`.
2. Build settings:
   | Setting | Value |
   |---|---|
   | Framework preset | None |
   | Build command | `bash cloudflare-build.sh` |
   | Build output directory | `site` |
   | Production branch | `main` |
3. **Environment variables** (same screen, under *Advanced*):
   | Name | Value |
   |---|---|
   | `PYTHON_VERSION` | `3.12` |
   | `NODE_VERSION` | `22` |
   | `LEPTO_REPO` | `theleptokurtic/theleptokurtic` (makes the Colab and correction links point at your repo) |
4. Click **Save and Deploy**. When it finishes you get a preview address like `theleptokurtic.pages.dev`. Open it and check the site.
5. From now on, every commit (yours, or the daily bot's) rebuilds and republishes automatically.

## Step 3: Connect theleptokurtic.com

1. In the Pages project → **Custom domains** → **Set up a custom domain** → type `theleptokurtic.com` → **Continue** → **Activate domain**. The domain is already on Cloudflare, so the DNS record is created for you.
2. Repeat for `www.theleptokurtic.com`. Optionally add a redirect rule so `www` forwards to the bare domain: **Rules → Redirect Rules**.
3. HTTPS certificates are issued automatically within a few minutes. Visit https://theleptokurtic.com.

## Step 4: Check Open in Colab

1. On any paper or review page, click **▶ Open in Colab**. The link has the form
   `https://colab.research.google.com/github/theleptokurtic/theleptokurtic/blob/main/notebooks/<entry>.ipynb`
   and works because the repo is public and the daily job commits `notebooks/`.
2. In Colab: **Runtime → Run all**. The first cell installs `yfinance`. Sign in with any Google account if asked.
3. If a Colab link shows "not found", the notebooks folder hasn't been committed yet. Run **Actions → Daily refresh → Run workflow** once.

## Daily automation: what runs when

| When | What | Where |
|---|---|---|
| Every day, 09:17 UTC | Discover papers → triage → card → score; read up to 25 open-access full texts; search GitHub for code for up to 30 papers; rebuild notebooks; commit | GitHub Actions (`refresh.yml`) |
| When a "Submit facts" issue is opened or edited | Check every number against its quote; comment the result | GitHub Actions (`submissions.yml`) |
| When a maintainer adds the label `approved` | Apply the facts, badge the card, commit, close the issue | GitHub Actions (`submissions.yml`) |
| Mondays, and on demand | Also refresh the Oxford Capital Strategies reviews | GitHub Actions |
| After every commit | Build site, search index and notebooks, then publish | Cloudflare Pages |
| Every pull request | Lint, 56 tests, strategy safety checks, test build | GitHub Actions (`ci.yml`) |

## Step 5: Turn on the full-text ladder (5 minutes)

1. **Contact email (needed for Unpaywall).** Settings → Secrets and variables → Actions → **Secrets** → New repository secret: `LEPTO_CONTACT_EMAIL` = an address you read. Unpaywall and OpenAlex ask for it. Use a secret, not a variable: the repo is public and variables show in job logs.
2. **Labels.** Issues → Labels → New label: `facts-submission` (any colour) and `approved` (green). Or in a terminal: `gh label create facts-submission` and `gh label create approved --color 2da44e`.
3. **Let workflows write.** Settings → Actions → General → Workflow permissions: **Read and write permissions**. If you protect `main` with required reviews, allow GitHub Actions to push, or the daily job and approvals can't commit.
4. **Try it.** Open any paper page on the site → **Submit facts**. The form opens with the card ID filled in. Within a minute the bot comments ✅ or ❌. Only people with triage or write access can add `approved`, so approval stays with you.

Nothing in the ladder stores or publishes PDFs or full text: cards keep facts and short quotes only. The Paper → Python notebook runs entirely in each reader's own Colab session.

## Troubleshooting Cloudflare

- **The site shows "Hello world".** Cloudflare is serving its starter Worker because no build has succeeded yet. Check the newest row in the Worker's **Deployments** tab.
- **Pushes don't start a build.** On GitHub, go to **Settings → Applications → Cloudflare Workers and Pages → Configure** and make sure `theleptokurtic` is among the allowed repositories. In Cloudflare, the Worker's **Settings → Builds** must not say "disconnected from your Git account".
- **Worker settings:** build command `bash cloudflare-build.sh`, deploy command `npx wrangler deploy`, root directory `/`. `wrangler.jsonc` tells the Worker to serve the built `./site` folder.

## Alternative: GitHub Pages instead of Cloudflare Pages

Set the repository variable `DEPLOY_TARGET` = `github-pages`, then **Settings → Pages → Source: GitHub Actions**. Point DNS at GitHub following GitHub's guide "Managing a custom domain for your GitHub Pages site". In Cloudflare, set those records to "DNS only" (grey cloud).

## Updating the glossary

When a new revision of the glossary .docx arrives:
```bash
pip install -e ".[glossary]"            # plus pandoc: https://pandoc.org/installing.html
python scripts/import_glossary.py "path/to/Quant_Hedge_Fund_Glossary - Rev 3.docx"
git add catalog/glossary && git commit -m "glossary: rev 3" && git push
```
