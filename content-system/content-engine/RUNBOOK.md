# Lucky Barista content engine: weekly runbook

This is what the scheduled run does every week, start to finish, with no person in the loop.
Cameron reviews on their own time. Anything that fails a check is **held, never published**.

- Engine folder (code + state): `/mnt/project-files/content-engine/` (code mirrored in the repo at `content-system/content-engine/`).
- Calendar: `calendar.csv` (52 weeks, Dec 28 2026 to Dec 20 2027). `slot` = `main` (Monday post) or `guide` (Thursday buyer guide, weeks 2G-13G, Jan 7 to Mar 25 2027). Each row is one blog post plus its pins.
- **Goal (Cameron, 2026-12-23): at least 10 Amazon Associates sales by 2027-06-20** (180 days from the new account). Every choice favors readers who are ready to buy: clear picks, Amazon items the store doesn't sell, gift posts 6-8 weeks before the holiday.
- Each week's work lives in `weeks/<NN>-<publish_date>/`.
- Kill switch: `AUTOPILOT` holds one word. `ON` = run. Anything else = do nothing but log "paused".
- Time zone for every date and time: America/Chicago.

## Cadence

| What | When | How many |
| --- | --- | --- |
| Main run | Thursday 1:47 pm Central, makes next Monday's `main` post | 1 a week |
| Guide run | Monday 1:47 pm Central, makes this Thursday's `guide` post (only while `guide` rows remain; otherwise logs "no guide" and stops) | Jan 4 to Mar 22 2027 |
| Main post | Goes live Monday 9:00 am Central (Shopify `publishDate`) | 1 a week |
| Guide post | Goes live Thursday 9:00 am Central | 12, Jan 7 to Mar 25 2027 |
| **Pins: 5 a day, every day** (Cameron, 2026-12-29): 4 link to blog posts, 1 is a product feature pin | 8:30 am, 12:30 pm, 4:30 pm, 7:30 pm and 9:30 pm Central | 35 a week |
| Morning pins (8:30 am) | Mon-Sun evergreen: fresh designs for earlier live posts (main run, `pins_evergreen`) | 7 a week |
| Midday pins (12:30 pm) | Thu-Wed for the guide while guides run (guide run); after March, Mon-Sun evergreen (main run) | 7 a week |
| **Product pin (4:30 pm)** | Mon-Sun, one store product a day, links straight to its product page (main run, `product_pins/`, see step 7b) | 7 a week |
| Evening pins (7:30 pm) | Mon-Sun, that week's main post | 7 a week (main run) |
| Late pins (9:30 pm) | Mon-Sun evergreen or a variant of a post already live that day (main run, `pins_evergreen`) | 7 a week |
| Learning pass | First run of each month | reads last month's pin results |

Higgsfield budget: about 6-8 images per post (3 blog + 3-5 pin photos) at 0.75 credits (nano_banana_3, 2k), plus retries: about 6 to 9 credits per post. **Jan-Mar 2027 (2 posts a week): 60 to 70 a month; after that 30 to 40.** Pin variants and evergreen pins reuse approved photos (no Higgsfield credits); Canva pins use Canva's own AI; product pins use the store's own product photos (no credits). Zernio: unlimited posts on the free tier (first 2 connected accounts free), so 35 pins a week costs nothing there (Pinterest via Zernio allows 25 posts per UTC day). Pinterest: never more than 4 pins a day to the same URL, and no two pins with the same image and headline.
**When the Higgsfield budget runs out, use Canva only (Cameron, 2026-12-29).** The run's Higgsfield budget is the figures above (about 9 credits per post plus retries); when the run has used it, or the balance is under 30, make every remaining new image in Canva (`create-design` for pins, `generate-image` for blog images), same gates. Code pins over photos that already passed review (free) are still fine for variants. If Canva also refuses (its AI credits ran out on 2026-12-29 after 2 designs; more Canva credits cost Cameron money, so never buy any), fill pin slots with code variants over approved photos; hold a post only if it can't get 2 passing blog images.

## The pipeline

```
 0 PREFLIGHT ─ 1 TOPIC ─ 2 RESEARCH ─ 3 WRITE ─ 4 WRITING GATE ──┐
                                              (rules + editor,   │ fail x3 → HOLD
                                               revise, max 3x)   │
 5 IMAGES ─ 6 IMAGE GATE (rules + visual, regen max 2x/slot) ─ 7 PINS ─ 8 PIN GATE
                                                                     │ <3 pins pass → pins HOLD
 9 PUBLISH POST (Shopify, scheduled) ─ 10 SCHEDULE PINS (Zernio) ─ 11 LOG + REPORT
```

### 0. Preflight
1. `cat AUTOPILOT` must be `ON`. Otherwise log `paused` and stop.
2. Higgsfield `balance` (under 30: Canva only for new images, see Cadence). Shopify connector answers a small query (shop name). `python3 zernio_post.py check` works (if not: still make and publish the post, mark pins `approved` but unposted, and report it).
3. `python3 /mnt/project-files/pinterest/pinterest_auth.py status` (keeps the Pinterest token alive; the run uses it in step 1 and the monthly pass).
4. Main run only: list what Zernio has scheduled from tomorrow to the end of the week you're about to schedule (`GET /v2/posts?status=scheduled`). Every day needs 5 pins (8:30 am, 12:30 pm, 4:30 pm product, 7:30 pm, 9:30 pm Central). Fill any empty blog slot with variants or evergreen pins that link to posts already live on that day (never to a post that isn't live yet), same pin gate.
5. If an earlier week is `held_retry`, do that week first (one retry), then the current week.

### 1. Topic
- Main run: the `main` row whose `publish_date` is the coming Monday. If that row is already `published` (the engine runs a week ahead since week 1 was done by hand), take the next `planned` main row instead.
- If amazon.com can't be fetched (bot check or blocked), reuse ASINs another week checked in the last 14 days, note it in `meta.json` and the summary, and don't add new unchecked ASINs. Guide run: the `guide` row whose `publish_date` is this Thursday (week folder `weeks/<NN>G-<date>/`).
- **Guide posts** (buyer guides): 450-800 words. Open with who it's for and the 3-5 things that matter when choosing, then 4-6 picks, each with one line on who it suits and why (from the product page and listing, never "we tested"), then how to set it up on a home coffee bar. Only Amazon items the store doesn't sell (no frothers, espresso machines, grinders, scales, milk jugs). Link the related main posts and at least one store product where it truly fits.
- `FLEX` rows: run `python3 /mnt/project-files/pinterest/pinterest_trends.py`, take the fastest-rising coffee keyword that fits a home coffee bar and isn't already covered by a live post (list articles with Shopify Admin GraphQL `articles`) or by the calendar. Write the chosen title and keyword into the row.
- **Google keyword:** the row's `google_keyword` (US monthly searches in `google_volume_us`, checked 2026-12-23 with Keywords Everywhere) is the search the post must win; `primary_keyword` is the Pinterest wording, used in pin copy. Read `seo_note` (rewrite-in-place instructions, terms another week owns). For FLEX rows or a stale keyword: `python3 seo_keywords.py candidates "<seed>" "<variant>"` (needs env KEYWORDS_EVERYWHERE_API_KEY, about 30 credits, cached in `seo/`). Pick the phrase whose wording matches what the post answers, prefer 300-20,000 searches (a young site can't win the giant head terms), and never one listed for another post in `seo/existing_posts.json` or the calendar. Put `google_keyword` and `secondary_keywords` (2-4) in `meta.json`.
- **Search intent:** look at what the keyword asks. "how to…"/"recipe" = steps or recipe first; "ideas" = a scannable list with pictures; "X vs Y" = the answer in the first two sentences, then a comparison table; "best/gifts" = a short pick list. Match that format; don't write an essay.
- Rows with `existing_draft`: start from that draft. It still goes through every gate below; drafts are not pre-approved.
- Rewrites of existing posts (calendar says "same handle"): update that article instead of creating one. Back up the old body to `weeks/<dir>/backup_<handle>.json` first.

### 2. Research (facts must be checkable)
- Find 2 to 4 sources with web search: published studies, SCA, manufacturer manuals, USDA/FDA for food safety, reputable coffee publications. Save them to `meta.json` → `sources` as `{url, what_it_supports}`.
- Amazon products (3 to 6): search Amazon (`curl --compressed` with a browser user agent works), open each `/dp/ASIN` page, confirm the title matches what the post says and that it's in stock. Save `{asin, name, checked}` in `meta.json` → `amazon_products`. Never promote an Amazon item that competes with the store's own winners (NanoFoamer, HiBREW machines).
- Store products (1 to 3): Shopify Admin GraphQL `products(query:"status:active")` with `totalInventory > 0` (the public products.json is now behind a bot check). Open the product page and describe only what it says. Link with `?utm_source=blog&utm_medium=post&utm_campaign=<handle>`.

### 3. Write
Write `post.html` (Shopify article body) and `meta.json` in the week folder.

**Style (Cameron's rules):**
- Lead with the payoff: the recipe, the setup, or the answer, in the first screen. Short sentences, plain words, numbers and steps. 450 to 900 words.
- If there are Amazon links, the first paragraph is exactly: `<p><em>As an Amazon Associate, Lucky Barista earns from qualifying purchases.</em></p>`
- Amazon links: `https://www.amazon.com/dp/ASIN?tag=luckybarist01-20` with `rel="sponsored nofollow"`. No shorteners, no other tags, **no prices**. The tracking ID changed from luckybarista-20 to luckybarist01-20 on 2026-12-23 (Cameron); qa_text.py holds any post with a different ID.
- **Never claim first-hand experience**: no "we tested", "we use", "our barista", "in my kitchen". Cameron isn't a barista and nothing here is tested. Say what the source says and link it in the same paragraph.
- Every number, percentage or "study says" gets a source link in the same paragraph.
- No chain brand names (Starbucks, Dunkin, 7 Brew): say "drive-thru style" or "coffee shop style". No health claims. No "the best", "#1", "guaranteed".
- Home coffee bar first: show how the reader makes it at home and which tools help. Link at least one store product.
- 2 to 3 images, each with alt text describing what's in it.

**SEO (checked by `qa_seo.py`, part of the writing gate):**
- `seo_title` (≤60 chars ideally) contains the Google keyword, ideally first; `meta_description` 120-155 chars, contains the keyword and says what the reader gets. The article title (the page H1) should contain it too.
- The keyword's words appear in the first two paragraphs (after the disclosure line). Say it once naturally; don't stuff it.
- No `<h1>` in the body (the theme prints the title as H1). H2s in order; at least one H2 uses the keyword or a secondary keyword in plain words.
- Handle: the keyword in kebab case, 6 words max (`how-to-make-cold-foam`). A rewrite keeps the old handle.
- Internal links: at least 2 other Lucky Barista posts (most related first; the live list is in `seo/existing_posts.json`) and at least 1 store product. Plain descriptive anchor text, never "click here".
- Alt text under ~125 chars, describes the scene, mentions the topic once where it's true.
- Amazon links `rel="sponsored nofollow"` (Google's rule for paid links). Source links stay plain.
- Structured data: the theme already outputs BlogPosting and breadcrumbs. Recipe posts set `meta.recipe = true` and end the body with one `<script type="application/ld+json">` Recipe block (name, image = the hero CDN URL, description, recipeIngredient, recipeInstructions as HowToStep, prepTime/totalTime, recipeYield). No ratings or reviews (we have none). No FAQ, HowTo or Product schema. Shopify keeps the script tag in article bodies (tested 2026-12-23).
- SEO never means longer: the 450-900 word style stays. If a section only exists for a keyword, cut it.

`meta.json`:
```json
{"week": 1, "title": "...", "seo_title": "<=70 chars", "meta_description": "<=160 chars",
 "handle": "kebab-case", "blog": "coffee-bar-essentials", "tags": ["..."],
 "primary_keyword": "...", "sources": [{"url": "...", "what_it_supports": "..."}],
 "amazon_products": [{"asin": "B0...", "name": "...", "checked": "2026-12-23"}],
 "store_products": ["handle"], "images": [{"slot": "hero", "prompt": "...", "file": "images/hero.png", "url": "..."}],
 "pins": [{"id": "p1", "template": "photo_title", "title": "<=100", "description": "<=500, says it contains affiliate links",
           "board": "Home Coffee Bar Ideas", "link": "https://www.luckybarista.com/blogs/<blog>/<handle>?utm_source=pinterest&utm_medium=organic&utm_campaign=wk<NN>&utm_content=p1",
           "spec": {"...": "make_pins.py fields"}}]}
```

### 4. Writing gate (proofread, review, revise)
1. **Rules:** `python3 qa_text.py weeks/<dir> --links`. Fix every hard fail yourself and re-run until it passes.
2. **Editor:** start a *fresh* reviewer with the Agent tool (general-purpose), giving it only the prompt in `templates/review_writing.md` and the week folder path. It hasn't seen the writing process, so it reads like a stranger. It returns a JSON verdict and edits the files itself.
3. Re-run `qa_text.py`. Then send the editor round 2 if its verdict was `REVISE`.
4. Pass = rules pass **and** editor verdict `PASS` (score ≥ 8/10, no blocking issue). Max 3 editor rounds. Still failing → **HOLD** (step 11).

### 5. Images
- Model `nano_banana_3`, resolution `2k`, `use_case` `product` or `places`. Blog images `3:2`; pin photos `2:3`. Use `generate_image_batch`, then `jobs_wait`; download each result URL into `weeks/<dir>/images/`.
- Prompt recipe: *photorealistic, natural window light, warm cream and caramel tones, real home kitchen counter, shallow depth of field, shot on a phone or 35mm*, plus the scene. Always add: *absolutely no text, no letters, no logos, no labels, no recognizable brand design*. Appliances must be described as *generic, with a plain squared body, plain knobs and no markings*: the image model otherwise draws near-copies of famous machines (week 1 lost 4 of 6 photos to Breville and Nespresso look-alikes). No colored aluminum capsules. Hands are fine; avoid faces.
- Keep espresso machines and grinders out of the hero role: even "generic" ones came back as Breville, Gaggia and Fellow look-alikes in week 1 (2 rounds). Build scenes around cups, syrups, pour-over gear, canisters, milk tools and shelves; if a machine must appear, make it a soft out-of-focus shape at the edge.
- Pin photos must actually show what the pin's list says (if the pin says "frother and pitcher", the photo has them), with every item fully in frame in the top 55-60% of a 2:3 image so the list card sits on empty counter.
- Images show generic, unbranded items. A picture never claims to be a specific Amazon product (Pinterest and Amazon rules).
- Pin photos: leave calm space where the template puts text (top band for most templates; bottom for `photo_title`).

### 6. Image gate
1. **Rules:** `python3 qa_image.py photo weeks/<dir>/images/*.png --library /mnt/project-files/content-engine/weeks` (size, sharpness, exposure, blank, near-duplicate of any earlier week).
2. **Visual review:** a *fresh* reviewer with `templates/review_images.md` opens every image and returns PASS/FAIL per image with the reason.
3. A failed image is regenerated with a prompt that fixes the named problem. Max 2 regenerations per slot. A blog image slot that still fails is dropped (post needs ≥ 2 images, else HOLD). A pin photo that still fails drops that pin.

### 7. Pins
- **Two design tools, alternate them for variety (Cameron, 2026-12-29):** each post's pins mix both. Odd-numbered pins (p1, p3, p5, p7) are rendered in code (`make_pins.py`, text drawn by us over Higgsfield photos). Even-numbered pins (p2, p4, p6) are made in **Canva**: `create-design` with `format: "Pinterest Pin"` and a brief that states the exact headline, subtitle, list lines and footer (`LUCKYBARISTA.COM · READ THE FULL GUIDE` or `· FULL RECIPE + TOOLS`), the cream/caramel/espresso palette, the scene for the photo, and "no logos, no brand names, no prices, no other text". Poll `get-create-design-async-job`, then `export-design` as PNG 1000x1500 and save it to `pins/pN.png`, with `pins/pN.canva.json` = `{"design_id": "...", "expected_text": [every line, exactly]}`. Canva's photo is AI-made too, so the same no-brand rules apply. If Canva is unavailable or its pin fails review twice, render that slot in code instead.
- Blog images can also alternate: Higgsfield by default; Canva `generate-image` (aspectRatio LANDSCAPE_3_2) is allowed for one blog image a week when it suits the scene better. Same image gate.
- Use the calendar's `pin_templates` in order for 3 to 5 designs with their own photos. Then fill the week to **7 pins** with variants: a different template, headline or color over an approved photo (or a different crop of a blog image). Each variant must look different at a glance (new headline + layout), never the same image twice.
- **Evergreen pins (main run, every week for the 8:30 am and 9:30 pm slots, plus the 12:30 pm slot from April 2027 when no guide run fills it):** 14 (or 21) fresh designs for earlier live posts, chosen by the latest `learnings.md` (best outbound clicks per 1,000 impressions first, then buyer guides and gift posts ahead of their holidays). Reuse those posts' approved photos with new headlines/templates. Put them in `meta.json` → `pins_evergreen` (same fields as `pins`; link to that older post with `utm_campaign=wk<NN>-evergreen`). They go through the same pin gate. Templates: `recipe_card`, `numbered_list`, `equation`, `problem_fix`, `photo_title`, `comparison` (fields in `make_pins.py`). Recipe numbers on pins must match the post exactly.
- Put each pin's `spec` in `meta.json`, then build `pins_spec.json` and run `python3 make_pins.py pins_spec.json weeks/<dir>/pins`. A `FAIL ... does not fit` means the copy is too long: shorten it and re-render (the renderer never shrinks text below readable size).
- Boards: use the account's existing boards (they already have pins and followers): Coffee Bar Ideas, Coffee Corner Ideas, Coffee Cart Setup Ideas, Iced Lattés, Ice Coffee, Coffee recipes, Barista Basics, Latté art, Espresso, Coffee Grinders. `python3 zernio_post.py check` lists them. A board name that doesn't exist is created automatically, so only invent one for a clearly new theme (e.g. Coffee Gift Ideas in Q4).

### 7b. Product feature pins (main run, 7 a week at 4:30 pm)
- Cameron (2026-12-29): the 5th pin each day is a product feature pin with high-detail product photos that show off the product's features, and it links straight to that product in the store.
- Pick 7 ACTIVE products with stock (`totalInventory` > 0) that have `lbpage.closeups` (HD close-ups `lb-<model>-c0/c1/c2-hd.jpg` on the Shopify CDN) and `lbpage.feature_points`. No product twice within 14 days (check earlier `product_pins/*/pins.json`). Mix machines, grinders and frothers. Store winners first (NanoFoamer and HiBREW).
- Folder `product_pins/<monday date>/`: `img/` (download the close-ups and gallery photos), `spec.json`, `pins/ppN.png`, `pins.json`. Template `product_feature` in `make_pins.py`: `photo` (hero), `details` (0-2 close-ups), `label` (product name), `title` (short benefit headline), `points` (3 × [bold, short line]), all taken only from that product's `feature_points`, `facts` or description. No prices, no claims the page doesn't make, no affiliate text (it's Cameron's own store). Footer `SHOP AT LUCKYBARISTA.COM · SEE EVERY FEATURE`.
- Photos: real store/maker photos only, never AI images of a real product. Skip a photo that shows another brand's pods or logos, baked-in marketing text, or an unrelated scene (e.g. a person sleeping); a hero must show the product clearly, logo whole or out of frame (set `fx`/`fy`).
- Gate: `qa_image.py pin`, then the same fresh visual reviewer (the maker's logo on the product is correct).
- `pins.json`: link `https://www.luckybarista.com/products/<handle>?utm_source=pinterest&utm_medium=organic&utm_campaign=product&utm_content=<id>`, a factual description that ends "Shop it at Lucky Barista.", board by type (The best espresso machines, Espresso, Coffee Grinders, Latté art, Our Products), `publish_at` 16:30 Central, `"ai_generated": false` (real photos). Schedule with `zernio_post.py schedule product_pins/<date>`.
- **Product tags:** Pinterest's API (and so Zernio) can't add product tags, and pins made through the API may not offer "Tag products" in the app later. The pin's link to the product page is the automatic part. Shoppable product pins need the Pinterest sales channel app in Shopify (catalog sync); that's Cameron's choice to install.

### 8. Pin gate
1. `python3 qa_image.py pin weeks/<dir>/pins/*.png` (code pins: exact size, text in safe area, no overlaps, contrast ≥ 3:1, no tiny text; Canva pins: size, sharpness, not blank, and flagged for a strict word-by-word text review).
2. The image reviewer also checks each rendered pin (text readable, nothing important covered, looks like the top pins in `pinterest-affiliate/pins-cold-foam/v2/DESIGN_NOTES.md`).
3. Fewer than 3 pins pass → pins **HOLD** (the post can still publish).

### 9. Publish the post (Shopify connector)
1. Images: `fileCreate` with `originalSource` = the Higgsfield result URL, `contentType: IMAGE`, alt text. Poll `node(id)` until `fileStatus: READY`, then swap each `src` in `post.html` to the Shopify CDN URL.
2. `articleCreate` (or `articleUpdate` for a rewrite) in the right blog: title, `body` (no HTML comments), `handle`, `tags`, `summary` (= meta description), `author {name: "Lucky Barista"}`, `isPublished: false` plus `publishDate` = Monday 09:00 Central as ISO with offset (Shopify schedules it; `isPublished: true` with a future date is rejected). SEO: metafields `global.title_tag` and `global.description_tag`.
3. Read the article back and confirm handle, publish date and body length. Save its id in `meta.json`.
4. Add the post's handle and its Google keyword(s) to `seo/existing_posts.json`, so later posts don't compete with it.

### 10. Schedule pins (Zernio)
1. Write `pins.json` (format in `zernio_post.py`): main run = its post's pins Mon-Sun at 19:30 Central, evergreen pins Mon-Sun at 08:30 and 21:30 (and at 12:30 from April), product pins Mon-Sun at 16:30 (step 7b); guide run = one pin a day from that Thursday to the next Wednesday at 12:30 Central. `publish_at` with offset; `status: approved` only for pins that passed step 8.
2. `python3 zernio_post.py schedule weeks/<dir> --dry-run` (uploads media and validates with Zernio, schedules nothing), then `python3 zernio_post.py schedule weeks/<dir>`. Confirm with `GET /v2/posts/{id}?include=platformOptions`. Failures stay `post_failed` and are retried at the start of the next run.

### 11. Log, hold and report
- Week folder gets `run_log.md`: topic, sources, products, gate results (every rules report and reviewer verdict), credits used, what was published and scheduled, links.
- `calendar.csv` status → `published`, `published_no_pins`, `held_retry` (first hold) or `held` (second hold, skipped for good).
- **HOLD** means: nothing from that part goes public. Files stay in the week folder with `HOLD.md` stating each failed check, so Cameron can fix and publish by hand if they want.
- Append one line to `log.csv`: `week,publish_date,title,status,post_url,pins_scheduled,credits,notes`.
- End the run with a short summary (it becomes the run's notification): what went out, what was held and why.

## Monthly learning pass (first run of each month)
1. For last month's pins: Pinterest analytics (`/v5/pins/{id}/analytics` via `pinterest_auth.py`, or Zernio analytics): impressions, saves, outbound clicks.
2. Shopify: sessions and orders with `utm_source=pinterest` by `utm_campaign` (ShopifyQL), and Amazon clicks if Cameron has added the Associates report to `reports/`.
3. Write `learnings.md` (newest month on top): which templates, topics and boards won by **outbound clicks per 1,000 impressions**, then saves.
4. Adjust only the *next month's* `pin_templates` mix toward the winners (keep at least one test template a week). Never change the calendar's topics except FLEX weeks.

## Files
| File | What |
| --- | --- |
| `calendar.csv` | 52-week plan (with Google keyword, volume, SEO notes) |
| `qa_seo.py` | SEO checks, called by qa_text.py |
| `seo_keywords.py` | Google keyword volumes and ideas (Keywords Everywhere, cached) |
| `seo/existing_posts.json` | Which search each live post already targets (cannibalization check) |
| `make_pins.py` | Pin renderer (all text drawn in code, exact spelling, fit-or-fail) |
| `qa_text.py` | Writing rules check |
| `qa_image.py` | Photo and pin quality check |
| `zernio_post.py` | Uploads and schedules pins on Pinterest via Zernio |
| `templates/review_writing.md` | Prompt for the fresh editor/proofreader |
| `templates/review_images.md` | Prompt for the fresh image reviewer |
| `fonts/` | Anton, Dancing Script, Montserrat (Google Fonts, OFL) |
| `AUTOPILOT` | Kill switch |
