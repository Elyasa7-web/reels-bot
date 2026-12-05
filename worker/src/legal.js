// Public pages the platforms ask for when registering an app (TikTok, Meta, Google):
// privacy policy, terms of service, and site-verification files stored in KV.

const page = (title, body) => new Response(
  `<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>${title}</title>` +
  `<body style="font:16px/1.6 system-ui;max-width:720px;margin:40px auto;padding:0 20px;color:#222">` +
  `<h1>${title}</h1>${body}<p><small>Whisperr Music · last updated 2026-12-05</small></p>`,
  { headers: { "content-type": "text/html; charset=utf-8" } });

const PRIVACY = `
<p>Whisperr Music ("we") runs an automated tool that creates short music-visualizer videos and
publishes them to our <b>own</b> Instagram, YouTube and TikTok accounts.</p>
<h3>What we access</h3>
<p>When the account owner connects a platform, we receive an access token and basic profile
information (account id and username) for that account only. We use it solely to upload our own videos.</p>
<h3>What we store</h3>
<p>Tokens are stored encrypted at rest in Cloudflare and are never shared, sold or shown publicly.
We do not collect data about other users or viewers.</p>
<h3>Deleting data</h3>
<p>Disconnecting a platform in the panel deletes its token. You can also revoke access in the
platform's own settings at any time.</p>
<h3>Contact</h3><p>Instagram: @whisperr.music</p>`;

const TERMS = `
<p>This service is a private tool used only by Whisperr Music to publish its own videos.
It is not offered to the public. By connecting an account you confirm you own it and allow the
tool to upload videos on its behalf. The service is provided "as is", without warranty.
Uploaded content must follow each platform's community guidelines.</p>
<h3>Contact</h3><p>Instagram: @whisperr.music</p>`;

export async function legalPages(url, env) {
  if (url.pathname === "/privacy") return page("Privacy Policy", PRIVACY);
  if (url.pathname === "/terms") return page("Terms of Service", TERMS);
  // site-verification files, e.g. /tiktokAbC123.txt (content saved in KV as verify:<file>)
  const m = url.pathname.match(/^\/([A-Za-z0-9_-]{4,80}\.txt)$/);
  if (m) {
    const body = await env.KV.get(`verify:${m[1]}`);
    if (body) return new Response(body, { headers: { "content-type": "text/plain; charset=utf-8" } });
  }
  return null;
}
