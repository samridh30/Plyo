import { supabase, isConfigured } from "./supabase.js";

const form = document.getElementById("login-form");
const note = document.getElementById("login-note");
const button = form.querySelector("button[type=submit]");

// Already signed in (e.g. just clicked a magic link)? Go straight to the members area.
const { data: { session } } = await supabase.auth.getSession();
if (session) location.replace("members.html");

const show = (msg, isError = false) => {
  note.textContent = msg;
  note.classList.toggle("error", isError);
};

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  if (!isConfigured) return show("Sign-in isn't connected yet.", true);

  const email = form.elements.email.value.trim().toLowerCase();
  button.disabled = true;
  const { error } = await supabase.auth.signInWithOtp({
    email,
    options: {
      // Only people you've approved (and invited) have accounts. Never create new ones here.
      shouldCreateUser: false,
      emailRedirectTo: new URL("members.html", location.href).href,
    },
  });
  button.disabled = false;

  if (error) {
    const notAllowed = /signups? not allowed|not found|otp_disabled/i.test(error.message);
    return show(
      notAllowed
        ? "This email doesn't have access yet. Join the waitlist and we'll email you when your spot opens."
        : error.status === 429
          ? "Too many attempts. Please wait a minute and try again."
          : "Couldn't send the link. Please try again.",
      true
    );
  }
  show(`Check ${email} for a sign-in link.`);
  form.reset();
});
