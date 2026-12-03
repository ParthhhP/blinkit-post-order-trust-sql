import re
import pandas as pd
from itertools import combinations
from collections import Counter

# 1. Load and anonymize (drop PII before saving anything for GitHub)
df = pd.read_csv("blinkit_low_star_reviews.csv")
df = df.drop(columns=["userName"], errors="ignore")
df["content"] = df["content"].fillna("").astype(str)
df["thumbsUpCount"] = df["thumbsUpCount"].fillna(0).astype(int)
df["text_clean"] = df["content"].str.lower().str.replace(r"\s+", " ", regex=True).str.strip()

# Drop ultra-short non-informative reviews (e.g., "bad", "worst app") for theme share
df["word_count"] = df["text_clean"].str.split().str.len()

# 2. Quick-commerce complaint taxonomy (includes Hinglish + Blinkit-specific patterns)
TAXONOMY = {
    "refund_support_friction": (
        r"\b(refund|customer care|customer support|support|chat|bot|helpline|no response|"
        r"call back|callback|resolved|resolution|coupon|promo code|wallet|credit|not credited|"
        r"return|replace|replacement|exchange|email|ticket|auto[- ]?close|scam|cheat|fraud|"
        r"paise wapas|money back)\b"
    ),
    "missing_wrong_mdnd": (
        r"\b(missing|missed|not delivered|marked delivered|mdnd|wrong item|wrong product|"
        r"wrong order|different item|incomplete|short|less quantity|half order|didn'?t receive|"
        r"did not receive|never received|item not)\b"
    ),
    "stale_expired_quality": (
        r"\b(expired|expiry|expire|stale|rotten|spoiled|fungus|smell|bad quality|poor quality|"
        r"old stock|melted|warm|not fresh|dry|insect|worm|fake|duplicate|used product)\b"
    ),
    "damaged_tampered": (
        r"\b(damaged|damage|broken|leaking|leaked|leakage|spilled|smashed|crushed|torn|"
        r"open pack|opened|seal|tampered|defective|not working|dent|packaging)\b"
    ),
    "late_cancel_rider": (
        r"\b(late|delay|delayed|waiting|hours?|cancel|cancelled|canceled|rider|delivery boy|"
        r"delivery partner|rude|behaviour|behavior|10 min|15 min|time|slow|never arrived)\b"
    ),
    "payment_fees_pricing": (
        r"\b(deducted|debited|payment|upi|paytm|charged|overpriced|expensive|high price|"
        r"handling charge|handling fee|delivery charge|delivery fee|surge|rain fee|"
        r"small cart|extra charge|gst|paise kat|pese cut|cash)\b"
    ),
    "app_ux_bugs": (
        r"\b(app|crash|bug|glitch|freeze|slow app|login|otp|location|address|map|gps|"
        r"update|error|loading|cart|checkout|out of stock|unavailable)\b"
    ),
}

# 3. Apply multi-label matching
tag_cols = list(TAXONOMY.keys())
for cat, pattern in TAXONOMY.items():
    df[cat] = df["text_clean"].str.contains(pattern, regex=True)

df["matched_tags"] = df[tag_cols].apply(
    lambda row: [col for col in tag_cols if row[col]], axis=1
)
df["tag_count"] = df["matched_tags"].str.len()

# 4. Summary Table: Volume, Share of Tagged Reviews, and Upvote-Weighted Severity
tagged_df = df[df["tag_count"] > 0]
print(f"Total reviews: {len(df)}")
print(f"Reviews with >=1 complaint theme: {len(tagged_df)} ({len(tagged_df)/len(df)*100:.1f}%)")
print(f"Short/generic untagged reviews (<4 words): {len(df[(df['tag_count']==0) & (df['word_count']<4)])}\n")

summary_rows = []
for cat in tag_cols:
    subset = df[df[cat]]
    summary_rows.append({
        "complaint_theme": cat,
        "review_count": len(subset),
        "pct_of_tagged": round(len(subset) / max(len(tagged_df), 1) * 100, 1),
        "avg_thumbs_up": round(subset["thumbsUpCount"].mean(), 2) if len(subset) else 0,
        "weighted_impact": int((subset["thumbsUpCount"] + 1).sum()),
    })

summary = pd.DataFrame(summary_rows).sort_values("review_count", ascending=False)
print("=== COMPLAINT DISTRIBUTION ===")
print(summary.to_string(index=False))

# 5. Co-occurrence pairs (shows which operational failures spiral into support failures)
pair_counts = Counter()
for tags in tagged_df["matched_tags"]:
    for pair in combinations(sorted(tags), 2):
        pair_counts[pair] += 1

print("\n=== TOP CO-OCCURRING PAIN POINTS ===")
for (a, b), cnt in pair_counts.most_common(6):
    print(f"  {a}  +  {b}: {cnt} reviews")

# 6. Audit sample of untagged substantive reviews (>=5 words) to spot missing keywords
untagged_substantive = df[(df["tag_count"] == 0) & (df["word_count"] >= 5)]
print(f"\n=== SAMPLE UNTAGGED SUBSTANTIVE REVIEWS ({len(untagged_substantive)} total) ===")
for text in untagged_substantive["content"].head(12):
    print(f"  - {text[:140]}")

# 7. Export clean anonymized dataset for Power BI / SQL
export_cols = ["at", "score", "appVersion", "thumbsUpCount", "content", "tag_count"] + tag_cols
df[export_cols].to_csv("blinkit_reviews_tagged.csv", index=False, encoding="utf-8-sig")
summary.to_csv("blinkit_complaint_summary.csv", index=False)
print("\nSaved blinkit_reviews_tagged.csv and blinkit_complaint_summary.csv")