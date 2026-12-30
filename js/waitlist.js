import { supabase, isConfigured } from "./supabase.js";

const form = document.getElementById("waitlist-form");
const note = document.getElementById("form-note");
const input = document.getElementById("email");
const button = form.querySelector("button[type=submit]");

form.addEventListener("submit", async (e) => {
  e.preventDefault();
  note.classList.remove("error");

  // Honeypot: real people never see or fill this field. Bots get a fake success.
  if (form.elements.company.value) {
    note.textContent = "You're on the list!";
    form.reset();
    return;
  }

  if (!isConfigured) {
    note.classList.add("error");
    note.textContent = "The waitlist isn't connected yet. Please try again soon.";
    return;
  }

  button.disabled = true;
  const email = input.value.trim();
  const { error } = await supabase.rpc("join_waitlist", { p_email: email });
  button.disabled = false;

  if (error) {
    note.classList.add("error");
    note.textContent = error.message.includes("invalid email")
      ? "That email doesn't look right. Mind checking it?"
      : "Something went wrong. Please try again in a moment.";
    return;
  }

  note.textContent = "You're on the list! We'll email you when your spot opens.";
  form.reset();
});
