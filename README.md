# Sundous Jamo: portfolio

**Live: https://sharif-git-dev.github.io/sundous-jamo-portfolio/**

A static site with no build step. A clapperboard falls out of the dark, lands upside down and opens on a film. The film plays for two seconds and stops, the picture house around it lights up, and scrolling moves the camera through the room.

## Run it locally

```
python .claude/devserver.py
```

Open http://localhost:5173. The page has to be served over http, because ES modules don't load from `file://`.

## Motion

On a device that asks for less motion (on Windows: Settings > Accessibility > Visual effects > Animation effects turned off), the site asks once before the opening whether to play with motion. The answer is remembered, and the Motion switch at the bottom of the page changes it at any time.

Two addresses skip the question, which is handy for testing:

- `?motion=full` always plays the full opening and the gliding camera.
- `?motion=reduce` always shows the calm version: no fall, and views that dissolve into each other.

## Add footage and a portrait

Edit `js/config.js`:

- `reel`: path to a video file, for example `assets/reel.mp4`. It plays on the cinema screen and inside the clapperboard, in place of the built-in sunset film. Use a muted, looping H.264 MP4 of about 10–20 seconds, 1920 px wide.
- `portrait`: path to a photo, for example `assets/portrait.jpg`. It replaces the "SJ" monogram in About. Use a 4:5 crop.

## Edit content

- All the text is in `index.html`.
- The title cards on the poster wall are drawn in `js/world/posters.js`.
- The cards and credits on the cinema screen are drawn in `js/world/reel.js`.
- The name on the clapperboard is part of the rendered opening. To change it, see `source/README.md`.

## Deploy

GitHub Pages publishes the `main` branch: every push is online a minute or two later.

To use another static host (Netlify, Vercel, Cloudflare Pages), upload everything except `source/`, `.claude/` and the `.md` files. There is nothing to build. If the address changes, for example to a domain of its own, change it in the head of `index.html` (three places), so shared links keep their preview picture. The host should support range requests for the two videos, which all of these do.

## How it is made

| Part | Files |
|---|---|
| The page, the opening sequence and the camera path | `js/main.js`, `js/path.js`, `js/motion.js` |
| The room: geometry and light baked in Blender | `assets/cinema/`, `js/world/cinema.js`, `js/world/theatre.js` |
| The falling clapperboard: rendered in Blender, with the film placed inside it live | `assets/film/opening-*.mp4`, `js/world/opening.js` |
| The screen: film, cards and credits | `assets/film/reel.mp4`, `js/world/reel.js` |
| The camera lens: focus, glow, projector beam, film colour and grain | `js/world/post.js` |
| Everything needed to render it again | `source/` |

## Libraries (vendored in `vendor/`)

- three.js 0.187 (MIT)
- GSAP 3.15 (standard no-charge GSAP licence)
- Lenis 1.3 (MIT)

Fonts: Gloock and Hanken Grotesk (SIL Open Font License), self-hosted in `assets/fonts/`.
