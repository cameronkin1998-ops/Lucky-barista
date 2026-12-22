# Pinterest content system

Goal: every product on luckybarista.com gets found on Pinterest through search, with Pins that target what people are searching for right now, published on a steady schedule without Cameron doing it by hand.

Pinterest is a search engine, not a feed. Pins keep getting traffic for months, so the job is: **right keywords + fresh Pins every day + a link to the product page**.

## The four layers

| Layer | What it does | How | Status |
| --- | --- | --- | --- |
| 1. Catalog | Every product exists on Pinterest as a shoppable Product Pin | The **Pinterest sales channel in Shopify** syncs the catalog automatically (already connected per `01-baseline-and-goals.md`) | Cameron to confirm the catalog is syncing (see checklist) |
| 2. Trends | Find what people search for on Pinterest this week | `pinterest_trends.py` pulls Pinterest's Trends API and merges coffee keywords into `keywords.csv`. Until it's connected, `keywords.csv` holds hand-picked seed keywords | Seed keywords live; API needs a token |
| 3. Pins for every product | 2 to 4 Pins per product, each with a different photo, angle (search / gift / how-to), keyword-rich title and description, the right board, and a UTM link | `build_pins.py` reads the live store and writes Pinterest's bulk-upload CSV with a scheduled publish date on every Pin | Live: first 94 Pins for all 35 products, 5 a day, Dec 22 to Jan 10 |
| 4. Creative Pins | Lifestyle stills and video Pins made in Higgsfield, which beat plain product photos on Pinterest | The daily `lucky-barista-daily-ugc` routine already makes one 2:3 carousel a day. Approved ones go into `creative_pins.csv` and get scheduled first | Routine live; hand-off to this CSV is new |

## Weekly routine (about 15 minutes for Cameron)

1. **Monday:** run the trends pull, then build next batch of Pins.
   ```bash
   python3 pinterest_trends.py            # needs PINTEREST_ACCESS_TOKEN; skip if not set up
   python3 build_pins.py --start <next Monday> --per-day 5
   ```
2. Open the CSV in `out/`, skim titles. Delete any row you don't like.
3. Pinterest (desktop) → Settings → **Import content** → **Upload .csv** → drop the file. Pinterest schedules each Pin to its publish date and emails a confirmation. Up to 200 Pins per file.
4. **Friday:** check Pinterest Analytics (top Pins by outbound clicks) and Shopify (sessions with `utm_source=pinterest`). Products and keywords that win get more Pins next week.

Later, the same CSV rows can be sent by the Ayrshare posting layer in `autonomy/README.md`, so even the upload step goes away.

## Connect Pinterest Trends (one-time, about 10 minutes)

The Trends API works on a free **Trial** developer app; no approval video is needed for reading trends.

1. Make sure the Pinterest account is a **business account**.
2. Go to developers.pinterest.com → **My apps** → **Connect app**, fill in the app name ("Lucky Barista content") and luckybarista.com's privacy policy URL. Wait for Trial approval (usually a few days).
3. In the app, generate an **access token** with the `user_accounts:read` scope.
4. Add it as `PINTEREST_ACCESS_TOKEN` in the project's **cloud environment settings** (never in chat or the repo), and allow `api.pinterest.com` in the environment's network settings.

## Daily API posting (the `lucky-barista-pinterest-daily` skill)

Once the app has **Standard** access, Claude posts directly every day:

1. The skill makes the day's creative Pins (Higgsfield stills, Canva title-overlay Pins, Runway video Pins), checks them by eye, and appends them to the queue `/mnt/project-files/pinterest/queue.csv`.
2. `build_pins.py --queue <queue> --limit N` tops the queue up with store-photo Pins for products that haven't been pinned lately.
3. `pinterest_post.py due --max 4` posts every due row through the API, labels AI-made media with Pinterest's AI disclosure, creates missing boards, and writes the Pin id back to the row. It saves after each Pin, so a crash never double-posts.

`pinterest_post.py check` confirms the token, account type and boards. `--dry-run` validates the queue without posting.

Token scopes for posting: `boards:read`, `boards:write`, `pins:read`, `pins:write`, `user_accounts:read`. Also allow `api.pinterest.com` in the environment's network settings.

Why the Standard upgrade is needed: Pins created by a Trial app are only visible to their creator ("sandbox"). Public posting needs Standard access: in My apps, click **Upgrade** and upload a short screen recording of the OAuth flow plus one API call (for example `pinterest_post.py check` in a terminal). Until it's approved, use the bulk CSV upload.

## Boards

Create these once (bulk upload also creates them automatically if missing). Write a 1 to 2 sentence keyword-rich description for each.

| Board | Products |
| --- | --- |
| Coffee Gift Ideas | Gift-angle Pins for anything under about $150 |
| Latte Art & Milk Frothing | Frothers, foamers, milk jug |
| Espresso at Home | Home espresso machines |
| Home Coffee Bar Ideas | Machines and capsule makers, styled as coffee-corner ideas |
| Travel & Camping Coffee | Portable espresso makers |
| Barista Tools & Accessories | Grinders, scales, WDT, shot mirror, thermometer |
| Capsule Coffee Machines | Multi-capsule machines |
| Coffee Shop Equipment | Ditting and FETCO shop grinders |

## Copy rules

- Titles under 100 characters and lead with the search keyword. Descriptions under 500, natural sentences, no hashtag stacks.
- Facts only from the listing. No reviews, "best-seller" or invented specs. Price bands ("Under $50") come from the live price at build time.
- Every link carries `utm_source=pinterest&utm_medium=organic&utm_campaign=pin-<YYYY-MM>&utm_content=<handle>-p<n>`.
- Sold-out products or products with no photo are skipped automatically.

## Files

| File | What |
| --- | --- |
| `build_pins.py` | Live catalog → scheduled bulk-upload CSV(s) in `out/` |
| `pinterest_trends.py` | Pinterest Trends API → `keywords.csv` (+ `trends_latest.json`) |
| `keywords.csv` | Keyword → board map per product category. `source` is `seed` or `trend:<type>:mom<growth>` |
| `pinterest_post.py` | Posts due rows of the queue through the API (image, carousel, video) |
| `creative_pins.csv` | Higgsfield lifestyle stills / video Pins to schedule first (`status = approved`) |

## Known limits

- Most store photos are square 800×800 on white. They work, but Pinterest favors 2:3 lifestyle images. Layer 4 (Higgsfield, 2:3) fixes that over time; a one-off 2:3 lifestyle image per product would cost roughly 2 Higgsfield credits each.
- Some product names in the store are long or lower-case ("Whisk milk frother three-in-one…"). Pin titles inherit them; fixing the Shopify title fixes the Pins.
- Video Pins in bulk need a public video URL and a `thumbnail` value; Higgsfield links must stay valid until the publish date.
