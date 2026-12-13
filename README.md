# Plyo

Landing page for Plyo, a plyometrics tutorial app. It's plain HTML, CSS and JS with no build step.

- `index.html`: page markup
- `styles.css`: design tokens, components and responsive rules
- `main.js`: scroll reveals, 3D tilt, move filters, stacked cards, waitlist form, and the hero's player controls
- `plyo-figure.js`: the `<plyo-figure>` web component, a 3D athlete (three.js, loaded from jsDelivr via the import map) that performs the squat jump and fires `phasechange`/`progress` events

Run it with `python3 -m http.server` and visit http://localhost:8000. Opening `index.html` straight from disk won't show the 3D figure, because browsers block ES modules on `file://`.

The waitlist form only works in the browser for now. Hook the `submit` handler in `main.js` up to your email provider.
