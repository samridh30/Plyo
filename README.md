# Plyo

Landing page and invite-only member area for Plyo, a plyometrics tutorial app. Plain HTML, CSS and JS with no build step, backed by [Supabase](https://supabase.com).

| File | What it is |
| --- | --- |
| `index.html`, `styles.css`, `main.js` | Public landing page |
| `plyo-figure.js`, `js/coach.js`, `js/moves-data.js` | 3D athlete element, the move coach player, and coaching content |
| `assets/plyo-athlete.glb`, `assets/moves-anim.json`, `assets/posters/` | Character + 12 animations, phase timings/cues, card art (all generated) |
| `blender/` | Python scripts that model, rig and animate the athlete in Blender |
| `login.html`, `js/login.js` | Sign-in by emailed link (invited people only) |
| `members.html`, `js/members.js` | Move library and video player for approved members |
| `js/waitlist.js` | Waitlist form → Supabase |
| `js/config.js` | Your Supabase URL and anon (public) key |
| `supabase/migrations/…sql` | Database tables, security rules and the private video bucket |
| `scripts/approve.mjs` | Lets people in from the waitlist in batches |

## The 3D athlete

Every move in the library is animated on one character that is modelled, rigged and animated entirely from code in Blender, so it can be rebuilt and tweaked at any time.

```sh
npm run serve                                   # then open http://localhost:8000
npm run build:athlete                           # rebuild GLB, timings and posters
npm run check:athlete                           # physics checks: floor contact, foot slide, clearance
```

The build needs Blender 4.4 or newer on your PATH (`brew install --cask blender`).

| Script | What it does |
| --- | --- |
| `blender/character.py` | Sculpts the body from lofted anatomy, fuses it with a voxel remesh, skins it to the rig, and dresses it: training tank, athletic shorts with flared lime-trimmed hems, and a small Plyo mark on the chest |
| `blender/rig.py` | Skeleton, plus a pose solver with two-bone leg IK so planted feet never slide |
| `blender/moves.py` | The 12 moves as timed tracks. Every flight follows real ballistics (g = 9.81) |
| `blender/humanize.py` | Makes every move read as a real person: follow-through, reactions to landings and take-offs, a steady gaze, pelvis and chest counter-rotation, weight shift, breathing and balance sway. Feet stay planted exactly where `moves.py` put them |
| `blender/build.py` | Builds everything and exports `assets/`. Flags: `--only`, `--sheet DIR` (QA frames), `--mp4 DIR`, `--posters DIR`, `--blend FILE` |
| `blender/check.py` | Reports floor penetration, planted-foot slide, prop clearance and IK over-reach per move |

Set `PLYO_HUMANIZE=0` before a build or check to export the raw choreography, which is handy for before/after comparisons.

To change a move, edit its keys in `blender/moves.py`, run `npm run check:athlete`, then `npm run build:athlete`. Coaching text (steps, mistakes, dose) is in `js/moves-data.js`, and the on-screen cue for each phase is in `moves.py`.

In the browser, `<plyo-figure exercise="box-jump" view="side">` plays any move. Clicking a library card opens the coach, with a phase timeline, ¼× and ½× slow motion, frame stepping (← →, Shift for whole phases), camera angles and drag-to-rotate. You can deep-link to a move with `index.html#move=depth-jump`.

## How access works

1. Visitors join the waitlist. Their email is stored as `pending`. Nobody can read the list from the browser.
2. You approve a batch with `npm run approve`. They're marked `approved` and get an invite email.
3. Only invited people can sign in, using an emailed link that proves they own the address.
4. The database only shows moves to signed-in users whose email is approved **and** confirmed.
5. Videos are in a **private** bucket. Members get signed links that expire after 10 minutes, and the viewer's email is shown as a faint watermark.
6. `npm run approve -- --revoke someone@x.com` cuts access immediately.

## Setup

1. **Create a project** at supabase.com (the free tier is fine).
2. **Run the SQL.** In the dashboard, open SQL Editor, paste `supabase/migrations/20261213000000_waitlist_and_videos.sql` and run it.
3. **Lock down sign-ups.** Go to Authentication → Sign In / Providers and turn off **Allow new users to sign up**. Invites still work. This stops anyone from creating an account without your approval.
4. **Set the redirect URLs.** Go to Authentication → URL Configuration:
   - **Site URL:** your live site, e.g. `https://plyo.app`
   - **Redirect URLs:** add `http://localhost:8000/members.html` and `https://<your-site>/members.html`
5. **Add the browser keys.** Go to Project Settings → API and copy the Project URL and the `anon` public key into `js/config.js`.
6. **Set up the admin script:**
   ```sh
   cp .env.example .env    # then fill in SUPABASE_URL, SUPABASE_SERVICE_ROLE_KEY, SITE_URL
   npm install
   ```
   The `service_role` key bypasses every security rule. It goes only in `.env`, which git ignores, and never in `js/`.
7. **Upload videos.** Go to Storage → `videos` and upload files at the paths listed in the `moves` table, e.g. `foundation/squat-jump.mp4`.
8. **Use a custom email sender** (Authentication → SMTP) before inviting real users. Supabase's built-in sender is rate-limited and meant for testing.

## Day to day

```sh
npm run serve                            # http://localhost:8000
npm run approve -- --list                # waitlist counts + next in line
npm run approve -- 10                    # approve & invite the next 10
npm run approve -- friend@example.com    # approve & invite specific people
npm run approve -- --revoke a@x.com      # remove access
```

To add a move, insert a row into `moves` (Table Editor) and upload its video to the matching path.

## Known limits

- **Bot sign-ups:** the waitlist form only has a hidden honeypot field to catch them. Before a public launch, add a CAPTCHA such as Cloudflare Turnstile.
- **Screen recording:** nothing can stop an approved member from recording a video or sharing their login. Signed links, the watermark and revoking access limit the damage.
