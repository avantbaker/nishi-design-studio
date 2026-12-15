# Images live in WordPress and are resized by Next.js on Vercel

Photos used to be served from imgix, linked from WordPress through ACF link fields. When imgix stopped serving them (403), every photo on the site broke and only a developer could fix it. We decided that the WordPress media library is the only place photos live: each image slot is a single WordPress image field that Nishi can change in the admin. Next.js's built-in image optimization on Vercel does the resizing and WebP conversion that imgix used to do, and no third-party image service sits in between.

## Considered Options

- **A replacement image service (e.g. Cloudinary) linked from WordPress**: rejected. It recreates the dependency that just broke, and photo changes would stay out of Nishi's hands.
- **Serving WordPress's own resized copies straight from Pantheon**: rejected. Next's image component was already used across the site, and Vercel's cache keeps image traffic off Pantheon.
