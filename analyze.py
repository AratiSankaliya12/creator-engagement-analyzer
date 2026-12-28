"""Turn raw channel + video data into creator metrics, tags, red flags and a score.

Input:  data/channels.csv, data/videos.csv  (from collect.py)
Output: data/creators_scored.csv            (one row per creator)
        report.md                           (findings)
"""

import re
from datetime import datetime, timezone

import pandas as pd

MIN_VIDEO_AGE_DAYS = 3      # newer videos are still gaining views, so skip them in averages
SHORT_MAX_SECONDS = 180     # YouTube Shorts can be up to 3 minutes

TOPICS = {
    "yoga": r"yoga|asana|pranayam|meditation",
    "diet & nutrition": r"diet|meal|protein|nutrition|recipe|calorie|eat|food|supplement",
    "weight loss": r"weight ?loss|fat ?loss|lose weight|belly fat|vajan|motapa",
    "muscle & gym": r"gym|muscle|bodybuild|biceps|chest|bulk|workout split|bench|deadlift|squat",
    "home workout": r"home workout|no equipment|without gym|ghar par|at home",
    "calisthenics": r"calisthenics|pull ?up|push ?up|handstand",
}
HINGLISH = r"\b(kaise|kare|karo|ke liye|kya|hai|nahi|kitna|sabse|aur|apne)\b"
TIERS = [(10_000, "micro (10K-100K)"), (100_000, "mid (100K-500K)"),
         (500_000, "macro (500K-1M)"), (1_000_000, "mega (1M+)")]


def seconds(iso: str) -> int:
    """'PT1H2M5S' -> 3725."""
    h, m, s = (re.search(rf"(\d+){unit}", iso) for unit in "HMS")
    return sum(int(x.group(1)) * mult for x, mult in ((h, 3600), (m, 60), (s, 1)) if x)


def language(titles: pd.Series) -> str:
    text = " ".join(titles).lower()
    devanagari = len(re.findall(r"[ऀ-ॿ]", text))
    if devanagari > 0.2 * len(text):
        return "Hindi"
    if devanagari or len(re.findall(HINGLISH, text)) >= 3:
        return "Hindi + English"
    return "English"


def topics(titles: pd.Series) -> str:
    text = " ".join(titles).lower()
    hits = {name: len(re.findall(pattern, text)) for name, pattern in TOPICS.items()}
    top = [name for name, n in sorted(hits.items(), key=lambda kv: -kv[1]) if n >= 2][:2]
    return ", ".join(top) or "general fitness"


def tier(subs: float) -> str:
    label = TIERS[0][1]
    for floor, name in TIERS:
        if subs >= floor:
            label = name
    return label


def creator_metrics(videos: pd.DataFrame, now: datetime) -> pd.DataFrame:
    v = videos.copy()
    v["published_at"] = pd.to_datetime(v["published_at"], utc=True)
    v["age_days"] = (now - v["published_at"]).dt.days
    v["seconds"] = v["duration"].map(seconds)
    v["is_short"] = v["seconds"] <= SHORT_MAX_SECONDS
    v["engagement"] = (v["likes"].fillna(0) + v["comments"].fillna(0)) / v["views"].where(v["views"] > 0)
    v.loc[v["likes"].isna(), "engagement"] = None   # can't judge engagement with hidden likes

    settled = v[v["age_days"] >= MIN_VIDEO_AGE_DAYS]
    rows = []
    for cid, g in v.groupby("channel_id"):
        s = settled[settled["channel_id"] == cid]
        span_days = max((g["published_at"].max() - g["published_at"].min()).days, 1)
        rows.append({
            "channel_id": cid,
            "videos_sampled": len(g),
            "median_views": s["views"].median(),
            "engagement_rate": s["engagement"].median(),
            "uploads_per_month": round(len(g) / span_days * 30, 1),
            "days_since_upload": int(g["age_days"].min()),
            "shorts_share": round(g["is_short"].mean(), 2),
            "likes_hidden_share": round(g["likes"].isna().mean(), 2),
            "top_video_share": round(s["views"].max() / s["views"].sum(), 2) if s["views"].sum() else None,
            "language": language(g["title"]),
            "topics": topics(g["title"]),
        })
    return pd.DataFrame(rows), v


def red_flags(row, niche_engagement: float) -> list[str]:
    flags = []
    if row.reach < 0.01:
        flags.append("low reach: recent videos get <1% of subscriber count")
    if row.days_since_upload > 60:
        flags.append(f"inactive: no upload in {row.days_since_upload} days")
    if row.likes_hidden_share > 0.5:
        flags.append("likes hidden on most videos")
    if pd.notna(row.engagement_rate) and row.engagement_rate > 3 * niche_engagement:
        flags.append("engagement far above niche median: check comments are real")
    if pd.notna(row.top_video_share) and row.top_video_share > 0.6:
        flags.append("one video drives most views (one-hit)")
    return flags


def score(df: pd.DataFrame) -> pd.DataFrame:
    """0-100 score from percentile ranks inside this group of creators, minus red flags."""
    pct = lambda col: df[col].rank(pct=True).fillna(0)
    activity = df["uploads_per_month"].clip(upper=12)      # more than 3 a week doesn't add value
    df["score"] = (
        40 * pct("engagement_rate")
        + 30 * pct("reach")
        + 20 * activity.rank(pct=True)
        + 10 * (1 - df["top_video_share"].fillna(1)).rank(pct=True)
        - 15 * df["flag_count"]
    ).clip(lower=0).round(1)
    return df


def why(row) -> str:
    parts = [f"{row.engagement_rate:.1%} engagement" if pd.notna(row.engagement_rate) else "engagement unknown",
             f"median {row.median_views:,.0f} views ({row.reach:.0%} of subs)",
             f"{row.uploads_per_month} uploads/month"]
    return "; ".join(parts)


def md_table(df: pd.DataFrame) -> str:
    head = "| " + " | ".join(df.columns) + " |\n|" + "---|" * len(df.columns)
    body = ["| " + " | ".join(str(x) for x in r) + " |" for r in df.itertuples(index=False)]
    return "\n".join([head, *body])


def report(df: pd.DataFrame, videos: pd.DataFrame) -> str:
    ok = df[df["flag_count"] == 0]
    by_tier = (df.groupby("tier")
               .agg(creators=("name", "count"), median_engagement=("engagement_rate", "median"),
                    median_reach=("reach", "median"))
               .reindex([t for _, t in TIERS]).dropna(how="all").reset_index())
    by_tier["median_engagement"] = by_tier["median_engagement"].map("{:.2%}".format)
    by_tier["median_reach"] = by_tier["median_reach"].map("{:.1%}".format)

    settled = videos[videos["age_days"] >= MIN_VIDEO_AGE_DAYS]
    fmt = settled.groupby("is_short")["engagement"].median()
    lang = df.groupby("language")["engagement_rate"].median().map("{:.2%}".format)

    flag_counts = pd.Series([f.split(":")[0] for fl in df["red_flags"] for f in fl]).value_counts()

    top = df.nlargest(10, "score")[["name", "tier", "language", "topics", "score", "why"]]
    return "\n".join([
        "# Indian fitness creators on YouTube: engagement report",
        "",
        f"Data: {len(df)} creators with 10K+ subscribers, {len(videos)} recent videos, "
        f"collected {datetime.now(timezone.utc):%d %b %Y} via the YouTube Data API.",
        "Engagement rate = (likes + comments) / views, median of each creator's recent videos "
        f"(videos younger than {MIN_VIDEO_AGE_DAYS} days skipped). Reach = median views / subscribers.",
        "",
        "## Engagement and reach by creator size",
        md_table(by_tier),
        "",
        "## Short vs long videos",
        f"- Shorts (3 min or less): median engagement **{fmt.get(True, float('nan')):.2%}**",
        f"- Long videos: median engagement **{fmt.get(False, float('nan')):.2%}**",
        "",
        "## Engagement by title language",
        md_table(lang.rename_axis("language").reset_index(name="median_engagement")),
        "",
        "## Red flags",
        f"{len(df) - len(ok)} of {len(df)} creators have at least one flag.",
        "",
        md_table(flag_counts.rename_axis("flag").reset_index(name="creators")) if len(flag_counts) else "None.",
        "",
        "## Top 10 shortlist (all sizes)",
        md_table(top),
        "",
        "Scores are relative to this group only, and flags are prompts for a human check, not verdicts.",
        "",
    ])


def main() -> None:
    now = datetime.now(timezone.utc)
    channels = pd.read_csv("data/channels.csv")
    videos = pd.read_csv("data/videos.csv")

    metrics, videos = creator_metrics(videos, now)
    df = channels.merge(metrics, on="channel_id")
    df["reach"] = df["median_views"] / df["subscribers"]
    df["tier"] = df["subscribers"].map(tier)

    niche_engagement = df["engagement_rate"].median()
    df["red_flags"] = df.apply(red_flags, axis=1, niche_engagement=niche_engagement)
    df["flag_count"] = df["red_flags"].map(len)
    df = score(df)
    df["why"] = df.apply(why, axis=1)

    out = df.sort_values("score", ascending=False)
    out.assign(red_flags=out["red_flags"].map(" | ".join)).to_csv("data/creators_scored.csv", index=False)
    open("report.md", "w", encoding="utf-8").write(report(df, videos))
    print(f"Scored {len(df)} creators. Niche median engagement: {niche_engagement:.2%}")
    print("Saved data/creators_scored.csv and report.md")


if __name__ == "__main__":
    main()
