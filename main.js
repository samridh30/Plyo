// Scroll reveal
const io = new IntersectionObserver(
  (entries) => {
    entries.forEach((e) => {
      if (e.isIntersecting) {
        e.target.classList.add("in");
        io.unobserve(e.target);
      }
    });
  },
  { threshold: 0.15, rootMargin: "0px 0px -40px 0px" }
);
document.querySelectorAll(".reveal").forEach((el, i) => {
  el.style.transitionDelay = `${(i % 4) * 70}ms`;
  io.observe(el);
});

// Nav shadow on scroll
const nav = document.querySelector(".nav");
const onScroll = () => nav.classList.toggle("scrolled", window.scrollY > 20);
window.addEventListener("scroll", onScroll, { passive: true });
onScroll();

// 3D tilt + spotlight
const finePointer = window.matchMedia("(pointer: fine)").matches;
const reducedMotion = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
if (finePointer && !reducedMotion) {
  document.querySelectorAll(".tilt").forEach((card) => {
    const max = card.classList.contains("phone") ? 10 : 5;
    card.addEventListener("pointermove", (e) => {
      const r = card.getBoundingClientRect();
      const px = (e.clientX - r.left) / r.width;
      const py = (e.clientY - r.top) / r.height;
      card.style.transform = `rotateX(${(0.5 - py) * max}deg) rotateY(${(px - 0.5) * max}deg)`;
      card.style.setProperty("--mx", `${px * 100}%`);
      card.style.setProperty("--my", `${py * 100}%`);
    });
    card.addEventListener("pointerleave", () => {
      card.style.transition = "transform 0.6s cubic-bezier(0.22, 1, 0.36, 1)";
      card.style.transform = "";
      setTimeout(() => (card.style.transition = ""), 600);
    });
  });
}

// Move library filters
const chips = document.querySelectorAll(".chip");
const moves = document.querySelectorAll(".move");
chips.forEach((chip) =>
  chip.addEventListener("click", () => {
    chips.forEach((c) => {
      c.classList.toggle("active", c === chip);
      c.setAttribute("aria-selected", c === chip);
    });
    const f = chip.dataset.filter;
    moves.forEach((m) => {
      const show = f === "all" || m.dataset.level === f;
      m.classList.toggle("hide", !show);
      m.classList.remove("pop");
      if (show) {
        void m.offsetWidth; // restart animation
        m.classList.add("pop");
      }
    });
  })
);

// Stacked cards: scale down cards as the next one covers them
const stackCards = [...document.querySelectorAll(".stack-card")];
if (!reducedMotion) {
  const updateStack = () => {
    stackCards.forEach((card, i) => {
      const next = stackCards[i + 1];
      if (!next) return;
      const overlap = card.getBoundingClientRect().bottom - next.getBoundingClientRect().top;
      const p = Math.min(Math.max(overlap / card.offsetHeight, 0), 1);
      card.style.transform = `scale(${1 - p * 0.06})`;
      card.style.filter = `brightness(${1 - p * 0.45})`;
    });
  };
  window.addEventListener("scroll", updateStack, { passive: true });
  updateStack();
}

// Waitlist form (front-end only: wire to your email provider / backend)
document.getElementById("waitlist-form").addEventListener("submit", (e) => {
  e.preventDefault();
  const input = document.getElementById("email");
  document.getElementById("form-note").textContent = `You're on the list! We'll email ${input.value} when your spot opens.`;
  input.value = "";
});

document.getElementById("year").textContent = new Date().getFullYear();

// 3D athlete in the hero: sync the app UI with the figure's movement phases
customElements.whenDefined("plyo-figure").then(() => {
  const fig = document.getElementById("jumper");
  if (!fig) return;
  const cues = document.querySelectorAll(".cue[data-phase]");
  const bar = document.getElementById("app-progress");
  const time = document.getElementById("app-time");
  const playBtn = document.getElementById("play-btn");
  const speedBtn = document.getElementById("speed-btn");
  const loopBtn = document.getElementById("loop-btn");
  const pauseIcon = playBtn.innerHTML;
  const playIcon = '<svg viewBox="0 0 24 24" width="18" height="18" aria-hidden="true"><path d="M8 5.5v13a1 1 0 0 0 1.5.86l10-6.5a1 1 0 0 0 0-1.72l-10-6.5A1 1 0 0 0 8 5.5Z" fill="currentColor"/></svg>';

  fig.addEventListener("phasechange", ({ detail }) =>
    cues.forEach((c) => c.classList.toggle("on", c.dataset.phase === detail.phase)));

  fig.addEventListener("progress", ({ detail: d }) => {
    bar.style.width = `${(d.t / d.duration) * 100}%`;
    const s = Math.floor(d.rep * d.duration + d.t);
    time.textContent = `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  });

  fig.addEventListener("playstate", () => {
    playBtn.innerHTML = fig.paused ? playIcon : pauseIcon;
    playBtn.setAttribute("aria-label", fig.paused ? "Play" : "Pause");
  });
  playBtn.addEventListener("click", () => fig.toggle());

  speedBtn.addEventListener("click", () => {
    const slow = fig.speed === 1;
    fig.speed = slow ? 0.5 : 1;
    speedBtn.classList.toggle("on", slow);
    speedBtn.textContent = slow ? "1×" : "0.5×";
  });

  loopBtn.addEventListener("click", () => {
    fig.loop = !fig.loop;
    loopBtn.classList.toggle("on", fig.loop);
    if (fig.loop && fig.paused) fig.play();
  });
});
