"""Answer a campaign brief from the scored data.

Examples
  python shortlist.py --top 10
  python shortlist.py --tier micro --language hindi --top 15
  python shortlist.py --topic yoga --min-subs 50000 --max-subs 300000
  python shortlist.py --topic "weight loss" --shorts --include-flagged
"""

import argparse

import pandas as pd

parser = argparse.ArgumentParser(description="Shortlist creators for a brief")
parser.add_argument("--tier", help="micro | mid | macro | mega")
parser.add_argument("--topic", help="e.g. yoga, diet, weight loss, gym, home workout")
parser.add_argument("--language", help="hindi | english")
parser.add_argument("--min-subs", type=int, default=0)
parser.add_argument("--max-subs", type=int, default=10**12)
parser.add_argument("--shorts", action="store_true", help="mostly Shorts creators only")
parser.add_argument("--include-flagged", action="store_true", help="also show creators with red flags")
parser.add_argument("--top", type=int, default=10)
args = parser.parse_args()

df = pd.read_csv("data/creators_scored.csv")
df["red_flags"] = df["red_flags"].fillna("")

mask = df["subscribers"].between(args.min_subs, args.max_subs)
if args.tier:
    mask &= df["tier"].str.startswith(args.tier.lower())
if args.topic:
    mask &= df["topics"].str.contains(args.topic.lower().split()[0], case=False)
if args.language:
    mask &= df["language"].str.lower().str.contains(args.language.lower())
if args.shorts:
    mask &= df["shorts_share"] >= 0.5
if not args.include_flagged:
    mask &= df["flag_count"] == 0

result = df[mask].sort_values("score", ascending=False).head(args.top)
if result.empty:
    print("No creators match this brief. Try fewer filters or --include-flagged.")
for rank, r in enumerate(result.itertuples(), start=1):
    print(f"{rank:2}. {r.name}  [{r.tier}, {r.subscribers:,.0f} subs, {r.language}, {r.topics}]  score {r.score}")
    print(f"    {r.why}")
    if r.red_flags:
        print(f"    flags: {r.red_flags}")
    print(f"    {r.url}")
