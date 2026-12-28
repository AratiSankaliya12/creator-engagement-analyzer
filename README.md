# Creator Engagement Analyzer: Indian fitness creators on YouTube

When a brand asks for "20 fitness creators, Hindi, 50K–300K subscribers, good engagement", someone usually checks profiles by hand.
This project automates that first pass: it collects public creator data, calculates the numbers marketers actually look at, flags suspicious accounts, and answers a brief with a ranked shortlist and a reason for each pick.

<!-- RESULTS -->

## Pipeline
| Step | File | What it does |
|---|---|---|
| 1. Collect | `collect.py` | YouTube Data API v3: searches 8 fitness terms (India region), gets channel stats, the latest 15 uploads per channel, and each video's views, likes, comments and duration. Every response is cached in `data/raw/` so re-runs cost no quota. Retries on 5xx, stops clearly on quota or bad requests. |
| 2. Analyse | `analyze.py` | Per creator: median views, **engagement rate** ((likes + comments) / views), **reach** (median views / subscribers), uploads per month, Shorts share, title language, main topics, red flags, and a 0–100 score. Writes `data/creators_scored.csv` and `report.md`. |
| 3. Shortlist | `shortlist.py` | Filters by tier, topic, language, subscriber range or Shorts, hides flagged creators by default, and prints the top matches with the reason. |

### Why the official API, not scraping
YouTube's terms and robots.txt don't allow bots on its pages or feeds. The API is free (10,000 units/day; one run uses about 1,000), stable, and returns exact counts.

### Red flags (prompts for a human check, not verdicts)
- **Low reach:** recent videos get under 1% of the subscriber count (inactive audience or bought subscribers).
- **Inactive:** no upload in 60+ days.
- **Likes hidden** on most videos, so engagement can't be judged.
- **Engagement over 3× the niche median:** worth checking the comments are real.
- **One-hit:** a single video brings 60%+ of recent views.

### Score
Percentile ranks inside this group: engagement 40%, reach 30%, upload activity 20% (capped at 12/month), consistency 10%; minus 15 per red flag.
Videos less than 3 days old are left out of the averages because they're still collecting views.

## Run it
```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
echo "YOUTUBE_API_KEY=your_key" > .env     # free key: Google Cloud Console → YouTube Data API v3
python collect.py
python analyze.py
python shortlist.py --tier micro --language hindi --top 10
```

## Limits and next steps
- Topics and language come from keyword rules on video titles, so they can miss. Next step: tag niche and content style with an LLM from titles and descriptions.
- Only YouTube. Instagram data needs Meta's Graph API with business-account access.
- Comment quality (spam, bots) isn't checked yet; the API's commentThreads endpoint would allow it.
- Search results depend on YouTube's ranking, so this is a sample of the niche, not a census.
