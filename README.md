# Creator Engagement Analyzer: Indian fitness creators on YouTube

When a brand asks for "20 fitness creators, Hindi, 50K–300K subscribers, good engagement", someone usually checks profiles by hand.
This project automates that first pass: it collects public creator data, calculates the numbers marketers actually look at, flags suspicious accounts, and answers a brief with a ranked shortlist and a reason for each pick.

## Results (snapshot, 28 Dec 2026)
**145 Indian fitness creators** (10K+ subscribers) and **2,155 recent videos**, found from 360 channels across 8 searches. Full report: [report.md](report.md) · scored data: [data/creators_scored.csv](data/creators_scored.csv).

- **Reach falls sharply with size:** micro creators (10K–100K) get a median **10.8%** of their subscriber count per video; mega creators (1M+) get **1.2%**. A big subscriber number doesn't mean a big audience for each video.
- **Engagement does not:** median engagement is 2.1% for micro, 2.8% for mid and 3.0% for macro creators. The common belief that smaller creators always engage better didn't hold in this sample.
- **Shorts engage slightly more** than long videos (2.5% vs 2.1% median).
- **Almost half (69 of 145) have at least one red flag**: 36 low reach, 26 inactive for 60+ days, 17 one-hit channels, 4 hiding likes. That's the manual checking this tool saves.

Example brief, "Hindi micro fitness creators, no red flags":
```
$ python shortlist.py --tier micro --language hindi --top 3
 1. Hindi Captain Workout  [micro, 33,700 subs, Hindi + English, muscle & gym, home workout]  score 83.9
    4.8% engagement; median 41,392 views (123% of subs); 14.5 uploads/month
 2. Priya transformations  [micro, 22,700 subs, Hindi + English, diet & nutrition, weight loss]  score 81.7
 3. Coach Tara             [micro, 45,000 subs, Hindi + English, diet & nutrition, weight loss]  score 62.7
```
Reach above 100% is possible: Shorts are shown to many people who don't subscribe.
This is a dated snapshot; re-run `collect.py` for fresh numbers.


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
