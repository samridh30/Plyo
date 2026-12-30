// Let people in from the waitlist, in batches you control.
//
//   npm run approve -- --list               show waitlist counts and the next people in line
//   npm run approve -- 10                   approve + invite the next 10 pending people (oldest first)
//   npm run approve -- a@x.com b@y.com      approve + invite specific emails
//   npm run approve -- --revoke a@x.com     take access away (videos stop loading immediately)
//
// Needs .env with SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY and SITE_URL (see .env.example).
// The service_role key bypasses all security rules: keep it on your machine only.

import { createClient } from "@supabase/supabase-js";

const { SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, SITE_URL } = process.env;
if (!SUPABASE_URL || !SUPABASE_SERVICE_ROLE_KEY || !SITE_URL) {
  console.error("Missing SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY or SITE_URL. Copy .env.example to .env and fill it in.");
  process.exit(1);
}

const admin = createClient(SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, {
  auth: { persistSession: false, autoRefreshToken: false },
});
const redirectTo = new URL("members.html", SITE_URL.endsWith("/") ? SITE_URL : SITE_URL + "/").href;

const args = process.argv.slice(2);
const die = (msg, err) => { console.error(msg, err?.message ?? ""); process.exit(1); };

async function list() {
  const counts = {};
  for (const status of ["pending", "approved", "revoked"]) {
    const { count, error } = await admin.from("waitlist").select("*", { count: "exact", head: true }).eq("status", status);
    if (error) die("Couldn't read the waitlist:", error);
    counts[status] = count;
  }
  console.log(`Pending: ${counts.pending}   Approved: ${counts.approved}   Revoked: ${counts.revoked}`);
  const { data } = await admin.from("waitlist").select("email, created_at").eq("status", "pending").order("created_at").limit(10);
  if (data?.length) {
    console.log("\nNext in line:");
    data.forEach((r, i) => console.log(`  ${String(i + 1).padStart(2)}. ${r.email}  (joined ${r.created_at.slice(0, 10)})`));
  }
}

async function approve(rows) {
  if (!rows.length) return console.log("Nobody to approve.");
  const { error } = await admin
    .from("waitlist")
    .update({ status: "approved", approved_at: new Date().toISOString() })
    .in("id", rows.map((r) => r.id));
  if (error) die("Couldn't approve:", error);

  for (const { email } of rows) {
    const { error: inviteError } = await admin.auth.admin.inviteUserByEmail(email, { redirectTo });
    if (!inviteError) console.log(`✓ ${email}: approved and invite sent`);
    else if (/already (been )?registered|already exists/i.test(inviteError.message))
      console.log(`✓ ${email}: approved (already has an account, they can sign in at login.html)`);
    else console.log(`! ${email}: approved, but the invite email failed: ${inviteError.message}`);
  }
}

if (!args.length || args[0] === "--list") {
  await list();
} else if (args[0] === "--revoke") {
  const emails = args.slice(1).map((e) => e.trim().toLowerCase());
  if (!emails.length) die("Usage: npm run approve -- --revoke a@x.com");
  const { data, error } = await admin.from("waitlist").update({ status: "revoked" }).in("email", emails).select("email");
  if (error) die("Couldn't revoke:", error);
  console.log(data.length ? `Revoked: ${data.map((r) => r.email).join(", ")}` : "No matching emails on the waitlist.");
} else if (/^\d+$/.test(args[0])) {
  const { data, error } = await admin
    .from("waitlist").select("id, email").eq("status", "pending").order("created_at").limit(Number(args[0]));
  if (error) die("Couldn't read the waitlist:", error);
  await approve(data);
} else {
  const emails = args.map((e) => e.trim().toLowerCase());
  // Add anyone not on the list yet (e.g. friends you invite directly), then approve them.
  const { error: upsertError } = await admin.from("waitlist").upsert(emails.map((email) => ({ email })), { onConflict: "email", ignoreDuplicates: true });
  if (upsertError) die("Couldn't add emails:", upsertError);
  const { data, error } = await admin.from("waitlist").select("id, email").in("email", emails);
  if (error) die("Couldn't read the waitlist:", error);
  await approve(data);
}
