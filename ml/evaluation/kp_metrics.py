"""Rare-event and alert metrics shared by validation and the frozen test."""

import numpy as np

BLOCK_SECONDS = 3 * 3600


def episode_starts(times, labels):
    continuous = np.r_[False, (np.diff(times) == BLOCK_SECONDS) & (labels[:-1] == 1)]
    return (labels == 1) & ~continuous


def average_precision(labels, probabilities):
    """Uninterpolated PR area, evaluating equal-score blocks together."""
    if not labels.sum():
        return None
    order = np.argsort(-probabilities, kind="stable")
    sorted_scores = probabilities[order]
    endpoints = np.r_[np.flatnonzero(np.diff(sorted_scores)), len(order) - 1]
    tp = np.cumsum(labels[order])[endpoints]
    return float(np.sum(np.diff(np.r_[0, tp]) * tp / (endpoints + 1)) / tp[-1])


def probability_metrics(labels, probabilities):
    if not len(labels):
        return {"average_precision": None, "brier": None, "reliability": []}
    reliability = []
    bins = np.minimum((probabilities * 10).astype(int), 9)
    for index in np.unique(bins):
        part = bins == index
        reliability.append({
            "lower": float(index / 10),
            "blocks": int(part.sum()),
            "mean_probability": float(probabilities[part].mean()),
            "event_frequency": float(labels[part].mean()),
        })
    return {
        "average_precision": average_precision(labels, probabilities),
        "brier": float(np.mean((probabilities - labels) ** 2)),
        "reliability": reliability,
    }


def alert_metrics(times, labels, alerts, eligible, period_days):
    positive = labels == 1
    starts = episode_starts(times, labels)
    groups = np.cumsum(starts)
    true_alerts = alerts & positive
    tp = int(true_alerts.sum())
    fp = int((alerts & ~positive).sum())
    positives = int(positive.sum())
    episodes = int(starts.sum())
    precision = tp / (tp + fp) if tp + fp else 0.0
    recall = tp / positives if positives else 0.0
    return {
        "blocks": len(labels), "positive_blocks": positives,
        "eligible_blocks": int(eligible.sum()), "forecast_coverage": float(eligible.mean()),
        "positive_blocks_without_forecast": int((positive & ~eligible).sum()),
        "true_alert_blocks": tp, "false_alert_blocks": fp,
        "false_alert_blocks_per_30_days": fp * 30 / period_days,
        "precision": precision, "recall": recall,
        "recall_given_forecast": tp / int((positive & eligible).sum()) if (positive & eligible).any() else 0.0,
        "f1": 2 * precision * recall / (precision + recall) if precision + recall else 0.0,
        "episodes": episodes,
        "episode_recall": len(np.unique(groups[true_alerts])) / episodes if episodes else 0.0,
        "onset_recall": int((alerts & starts).sum()) / episodes if episodes else 0.0,
    }


def meets_acceptance(metrics, acceptance):
    return (
        metrics["false_alert_blocks_per_30_days"] <= acceptance["max_false_alert_blocks_per_30_days"]
        and metrics["episode_recall"] >= acceptance["min_episode_recall"]
        and metrics["onset_recall"] >= acceptance["min_onset_recall"]
        and metrics["forecast_coverage"] >= acceptance["min_forecast_coverage"]
    )
