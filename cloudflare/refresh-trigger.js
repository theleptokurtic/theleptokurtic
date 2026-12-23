// Cloudflare Worker "theleptokurtic-cron": starts the GitHub "Daily refresh" workflow on time.
//
// Why: GitHub's own `schedule:` trigger ran our job 6-10 hours late every day (Dec 17-22, 2026), while a
// manual "Run workflow" (workflow_dispatch) starts within a minute. Cloudflare cron triggers fire on time, so
// this Worker presses "Run workflow" through GitHub's API at the scheduled minute.
//
// Setup (dashboard): paste this file as the Worker's code; add a Secret named GH_TOKEN holding a fine-grained
// GitHub token limited to the theleptokurtic/theleptokurtic repository with "Actions: Read and write" only;
// add a Cron trigger (UTC), e.g. "17 9 * * *" = 02:17 in Phoenix.
// The token never appears in this file or in the repository.

const DISPATCH =
  "https://api.github.com/repos/theleptokurtic/theleptokurtic/actions/workflows/refresh.yml/dispatches";

export default {
  async scheduled(event, env, ctx) {
    // Mondays also refresh the practitioner reviews, as the GitHub schedule did.
    const monday = new Date(event.scheduledTime).getUTCDay() === 1;
    const res = await fetch(DISPATCH, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${env.GH_TOKEN}`,
        Accept: "application/vnd.github+json",
        "X-GitHub-Api-Version": "2022-11-28",
        "User-Agent": "theleptokurtic-cron",
      },
      body: JSON.stringify({ ref: "main", inputs: { reviews: monday ? "true" : "false" } }),
    });
    // GitHub answers 204 No Content on success; anything else shows up in the Worker's logs as an error.
    if (res.status !== 204) {
      throw new Error(`GitHub refused the dispatch: ${res.status} ${await res.text()}`);
    }
  },

  // Visiting the Worker's address does nothing (no secrets, no trigger).
  async fetch() {
    return new Response("theleptokurtic cron trigger: nothing to see here.\n", { status: 404 });
  },
};
