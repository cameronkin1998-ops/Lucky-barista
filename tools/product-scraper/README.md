# Product scraper → Shopify bulk-import CSV

Turns product page URLs into a CSV you can upload in **Shopify admin → Products → Import**.

## What it can scrape

| Source | How well | Why |
| --- | --- | --- |
| Any Shopify store (product, collection or whole store) | Full data: every variant, option, SKU, barcode, price, compare-at price, weight and all images | Uses Shopify's public product JSON |
| Most other stores (WooCommerce, BigCommerce, brand sites) | Title, description, brand, price, images, SKU and variants when the page lists them | Reads the schema.org product data stores publish for Google |
| Amazon, AliExpress, Temu, Walmart | Usually blocked (captcha page) | These sites block plain scrapers. Use a paid scraping API or the supplier's own CSV/feed |

## Setup (once)

```bash
pip install -r requirements.txt
```

## Use

```bash
# one or more product pages
python scrape_products.py https://supplier.com/products/milk-frother https://other.com/item/123

# a text file of URLs (one per line, # for comments)
python scrape_products.py --file urls.txt -o import.csv

# a whole Shopify collection, or a whole Shopify store
python scrape_products.py https://supplier.com/collections/espresso-tools --limit 50
python scrape_products.py https://supplier.com --all

# price for resale: supplier price x1.8, ending in .99, supplier price saved as cost
python scrape_products.py --file urls.txt --markup 1.8 --price-ending .99 --cost-from-source \
  --vendor "Lucky Barista" --tags "new-arrival, gift" --type "Coffee Accessories"
```

Options: `--status draft|active|archived` (default **draft**, so nothing goes live until you review it),
`--inventory N` to track stock with a starting quantity, `--delay` seconds between requests (default 1).

Each run writes two files:

- `products_import.csv`: the file to upload to Shopify (current Shopify template column names).
- `products_import_sources.csv`: which page each product came from, for your records.

## Before you upload

1. Open the CSV and check titles, prices and descriptions.
2. Rewrite supplier descriptions in your own words, and only use photos you have the right to use.
   Copying a competitor's text and images word for word can get listings taken down.
3. In Shopify: **Products → Import → upload the CSV**. Tick "Overwrite products with matching
   handles" only if you mean to update existing products.
