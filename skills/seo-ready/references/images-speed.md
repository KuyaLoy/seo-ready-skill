# Images and speed

| Check | Right | Usual fix |
|---|---|---|
| image-alt | Every `<img>` has `alt`. A content photo has words. Decoration, and an image in a link that already has text, has `alt=""` | The media library's alt field, printed by the template. SEO sends the words: exactly those. None sent: plain words for what the photo shows |
| image-labels | One photo, one subject; no "concept", "render" or "draft" picture | Two pages call one photo two things: the client says what it is |
| image-size | `width` and `height` on each image; the first big one not lazy | `wp_get_attachment_image()` or the framework's image component sets both |
| share-image | `og:image` on every page (1200 x 630), with `og:image:alt` | A default in the SEO plugin, plus the page's own photo where there is one. Google may use it as the page's picture: no logo, no text on it |

A photo that matters is an `<img>`, not a CSS background: Google does not index those. WebP or AVIF, with `srcset` and
`sizes`. Unused files in the media library are the client's: list them, delete nothing without the go.

## Speed: measure, then fix
Lighthouse mobile, three runs, one page per template; PageSpeed Insights for real visitors' numbers when the site has
them.

| Good | At the 75th percentile of visits |
|---|---|
| LCP | 2.5 s or less |
| INP | 200 ms or less |
| CLS | 0.1 or less |

1. **LCP:** the biggest thing on the first screen is in the HTML, not lazy, `fetchpriority="high"` on that one image
   only, right size for mobile, no slider or script before it. Then server time: page cache, CDN.
2. **CLS:** sizes on images, video, embeds and banners; fonts with `font-display: swap` and a close fallback.
3. **INP:** less JavaScript. Load chat, map and video only on click or on scroll.
4. Fonts on our own server, one or two files, preloaded. CSS and JavaScript only where they are used.

Core Web Vitals are part of Google's ranking, but a good score does not promise a position.

**By eye:** 390 px wide: no sideways scroll, text 16 px, buttons 44 px high, contrast 4.5:1 (large text 3:1), also on
photos.

## Sources (read 2026-12-29)
web.dev/articles/ : vitals, optimize-lcp, optimize-cls . developers.google.com/search/docs/appearance/google-images and
.../page-experience
