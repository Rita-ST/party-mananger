// n8n "Code" node (JavaScript, mode: Run Once for Each Item)
// Put it right after the Webhook node. It rejects anything not signed
// by our Python app.
//
// Setup:
//   1. On the n8n server set env vars:
//        N8N_WEBHOOK_SECRET=<same value as in the Python .env>
//        NODE_FUNCTION_ALLOW_BUILTIN=crypto
//   2. If $env is blocked, set N8N_BLOCK_ENV_ACCESS_IN_NODE=false
//      (or store the secret in an n8n credential instead).

const crypto = require('crypto');

const headers = $json.headers;
const body = JSON.stringify($json.body);          // compact, same as Python side
const ts = parseInt(headers['x-timestamp'], 10);
const sig = headers['x-signature'] || '';

const age = Math.abs(Date.now() / 1000 - ts);
if (!ts || age > 300) throw new Error('Request too old or missing timestamp');

const expected = crypto
  .createHmac('sha256', $env.N8N_WEBHOOK_SECRET)
  .update(`${ts}.${body}`)
  .digest('hex');

const a = Buffer.from(expected);
const b = Buffer.from(sig);
if (a.length !== b.length || !crypto.timingSafeEqual(a, b)) {
  throw new Error('Bad signature');
}

return { json: $json.body };   // only the verified data goes on
