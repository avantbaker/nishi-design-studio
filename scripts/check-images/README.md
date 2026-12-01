# Rendered-site image check

The definition of done for #14: every public page shows only images that load, none from imgix, and no malformed image URL.

```sh
yarn check:images http://localhost:3000          # a local production build: yarn build && yarn start
yarn check:images https://<preview>.vercel.app   # a Vercel preview
```

It needs Google Chrome installed. It drives Chrome headless through `playwright-core`, which downloads no browser of its own. Set `CHROME_PATH` to use another Chrome or Chromium binary. A headless browser is needed because some images render only in the browser: the Spaces index builds its grid of Space cards client-side.

A run takes several minutes, mostly Next's image optimizer resizing full-size originals the first time each is asked for. It exits 1 if it finds anything.

## What it does

1. **Loads every public page in scope**: home, about, expertise, press, blog index, contact, legal and the Spaces index, then every Space page linked from any of them. Only links to Space pages are followed, so `style-guide`, `comingsoon` and blog detail pages are never loaded. Each page is scrolled to the bottom so lazy images load.
2. **Collects every image slot each page shows**:
   - every `<img>`, with its `src` and `srcset`, together with the no-JavaScript fallback (`<noscript>`) Next renders beside it
   - every element, and its `::before` and `::after`, showing a CSS background image
   - for a `/_next/image` URL, also the original photo in its `url` parameter

   Inline `data:` placeholders are skipped.
3. **Reports, per image slot**, any URL that:
   - doesn't return 200 with an `image/*` content type (network errors and 5xx are retried twice first)
   - refers to imgix
   - is malformed: empty, or containing `undefined` or `null`
4. **Searches the code and config** (tracked and untracked files, not ignored ones) for "imgix". It skips `docs/`, `CONTEXT.md`, the one-off restore tooling (`scripts/restore-plan/`, `scripts/wordpress-setup-wizard.sh`) and this check itself, which mention imgix by design.
5. **Searches WordPress field values** for "imgix": every ACF field on posts and pages, over the public REST API of `WP_BASE_URL` (from the environment or `.env.local`; Live by default).

## Reading the report

Slots are named by the nearest `data-image-slot` attribute, such as `featured image`. Without one, a slot is named after the styled component around it, such as `image-grid ImgWrapper`. The "Image slots by kind" table counts slots and failures per name.
