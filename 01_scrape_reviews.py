import time
import pandas as pd
from google_play_scraper import Sort, reviews

APP_ID = "com.grofers.customerapp"  # Blinkit customer app
TARGET_PER_STAR = 1000              # 1,000 one-star + 1,000 two-star = 2,000 reviews
BATCH_SIZE = 200                    # Max per request is ~200

all_reviews = []

for star in [1, 2]:
    collected = 0
    token = None
    print(f"Fetching {star}-star reviews...")

    while collected < TARGET_PER_STAR:
        batch, token = reviews(
            APP_ID,
            lang="en",
            country="in",
            sort=Sort.NEWEST,         # Use Sort.MOST_RELEVANT for high-upvote complaints
            count=BATCH_SIZE,
            filter_score_with=star,   # Filter strictly by star rating (1 to 5, or None for all)
            continuation_token=token
        )

        if not batch:
            break

        all_reviews.extend(batch)
        collected += len(batch)
        print(f"  {star}-star collected: {collected}")

        if token is None:
            break

        time.sleep(1.5)  # Polite pause to avoid IP throttling

# Convert to DataFrame and keep core columns
df = pd.DataFrame(all_reviews)
cols = ["userName", "score", "content", "at", "appVersion", "thumbsUpCount"]
df = df[[c for c in cols if c in df.columns]]

# Remove duplicates and save
df.drop_duplicates(subset=["userName", "at", "content"], inplace=True)
df.to_csv("blinkit_low_star_reviews.csv", index=False, encoding="utf-8-sig")

print(f"\nSaved {len(df)} unique reviews to blinkit_low_star_reviews.csv")
print(df.head(3))