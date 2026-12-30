import { supabase, isConfigured } from "./supabase.js";
import { VIDEO_URL_TTL } from "./config.js";

const $ = (id) => document.getElementById(id);
const grid = $("member-moves");
const status = $("member-status");
const player = $("player");
const video = $("player-video");

const setStatus = (msg) => { status.textContent = msg; status.hidden = !msg; };

async function init() {
  if (!isConfigured) return setStatus("Supabase isn't configured yet: fill in js/config.js.");

  const { data: { session } } = await supabase.auth.getSession();
  if (!session) return location.replace("login.html");

  $("member-email").textContent = session.user.email;
  $("watermark").textContent = session.user.email;

  // The database enforces this too (RLS); this check only picks the right message.
  const { data: approved, error: approvalError } = await supabase.rpc("is_approved");
  if (approvalError) return setStatus("Couldn't check your access. Please refresh.");
  if (!approved) {
    return setStatus("Your account doesn't have access right now. If you think that's a mistake, reply to your invite email.");
  }

  const { data: moves, error } = await supabase.from("moves").select("*").order("sort");
  if (error) return setStatus("Couldn't load moves. Please refresh.");

  setStatus("");
  grid.replaceChildren(...moves.map(card));
}

function card(move) {
  const el = document.createElement("button");
  el.type = "button";
  el.className = "move glass";
  el.dataset.level = move.level;
  el.innerHTML = `
    <span class="lvl"></span>
    <h4></h4>
    <p></p>
    <span class="move-meta"></span>`;
  // textContent (not innerHTML) for data from the database.
  el.querySelector(".lvl").textContent = move.level;
  el.querySelector("h4").textContent = move.title;
  el.querySelector("p").textContent = move.summary;
  el.querySelector(".move-meta").textContent = `${move.body_part} · ${move.minutes} min`;
  el.addEventListener("click", () => play(move));
  return el;
}

async function play(move) {
  $("player-title").textContent = move.title;
  $("player-error").hidden = true;
  video.removeAttribute("src");
  player.showModal();

  // Signed URL: only issued if Storage RLS says this user is approved, and expires after VIDEO_URL_TTL.
  const { data, error } = await supabase.storage.from("videos").createSignedUrl(move.video_path, VIDEO_URL_TTL);
  if (error) {
    $("player-error").hidden = false;
    $("player-error").textContent = /not found/i.test(error.message)
      ? "This video is coming soon."
      : "Couldn't load this video. Please try again.";
    return;
  }
  video.src = data.signedUrl;
  video.play().catch(() => {});
}

player.addEventListener("close", () => { video.pause(); video.removeAttribute("src"); video.load(); });
$("player-close").addEventListener("click", () => player.close());
video.addEventListener("contextmenu", (e) => e.preventDefault());

$("sign-out").addEventListener("click", async () => {
  await supabase.auth.signOut();
  location.replace("index.html");
});

// Signed out in another tab, or the session was revoked.
supabase.auth.onAuthStateChange((event) => {
  if (event === "SIGNED_OUT") location.replace("login.html");
});

init();
