"""Summarize executor activity from a completed Spark 4 event log."""

import json
from collections import Counter, defaultdict

FIT_JOB_GROUP = "kp-model-fit"


def summarize_fit_events(events):
    """Count successful fit tasks, excluding validation predictions and model writes."""
    fit_stages = set()
    executors = {}
    fit_tasks = Counter()
    stage_executors = defaultdict(set)
    tasks_per_stage = Counter()

    for event in events:
        kind = event["Event"]
        if kind == "SparkListenerExecutorAdded":
            info = event["Executor Info"]
            executors[event["Executor ID"]] = {"host": info["Host"], "cores": info["Total Cores"]}
        elif kind == "SparkListenerJobStart":
            if (event.get("Properties") or {}).get("spark.jobGroup.id") == FIT_JOB_GROUP:
                fit_stages.update(event["Stage IDs"])
        elif kind == "SparkListenerTaskEnd":
            stage = event["Stage ID"]
            if stage in fit_stages and event["Task End Reason"]["Reason"] == "Success":
                executor = event["Task Info"]["Executor ID"]
                fit_tasks[executor] += 1
                stage_executors[stage, event["Stage Attempt ID"]].add(executor)
        elif kind == "SparkListenerStageCompleted":
            info = event["Stage Info"]
            if info["Stage ID"] in fit_stages and "Failure Reason" not in info:
                tasks_per_stage[info["Number of Tasks"]] += 1

    return {
        "executors": {
            executor: {**executors.get(executor, {}), "successful_fit_tasks": fit_tasks[executor]}
            for executor in sorted(executors.keys() | fit_tasks.keys())
        },
        "fit_stages_by_task_count": dict(sorted(tasks_per_stage.items())),
        "fit_stages_with_tasks_on_multiple_executors": sum(
            len(used) > 1 for used in stage_executors.values()
        ),
    }


def read_fit_events(path):
    with path.open(encoding="utf-8") as log:
        return summarize_fit_events(json.loads(line) for line in log)
