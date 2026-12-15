import unittest

from ml.training.spark_runtime import FIT_JOB_GROUP, summarize_fit_events


def job(stage, properties):
    return {"Event": "SparkListenerJobStart", "Stage IDs": [stage], "Properties": properties}


def task(stage, executor, reason="Success"):
    return {"Event": "SparkListenerTaskEnd", "Stage ID": stage, "Stage Attempt ID": 0,
            "Task End Reason": {"Reason": reason}, "Task Info": {"Executor ID": executor}}


class SparkRuntimeTest(unittest.TestCase):
    def test_counts_only_successful_fit_tasks_and_records_partition_counts(self):
        events = [
            {"Event": "SparkListenerExecutorAdded", "Executor ID": "1",
             "Executor Info": {"Host": "spark-worker-1", "Total Cores": 2}},
            {"Event": "SparkListenerExecutorAdded", "Executor ID": "2",
             "Executor Info": {"Host": "spark-worker-2", "Total Cores": 2}},
            job(10, {"spark.jobGroup.id": FIT_JOB_GROUP}),
            task(10, "1"),
            task(10, "2", "ExecutorLostFailure"),
            task(10, "2"),
            {"Event": "SparkListenerStageCompleted",
             "Stage Info": {"Stage ID": 10, "Number of Tasks": 2}},
            job(11, None),
            task(11, "1"),
            {"Event": "SparkListenerStageCompleted",
             "Stage Info": {"Stage ID": 11, "Number of Tasks": 1}},
        ]
        result = summarize_fit_events(iter(events))
        self.assertEqual(result["executors"], {
            "1": {"host": "spark-worker-1", "cores": 2, "successful_fit_tasks": 1},
            "2": {"host": "spark-worker-2", "cores": 2, "successful_fit_tasks": 1},
        })
        self.assertEqual(result["fit_stages_by_task_count"], {2: 1})
        self.assertEqual(result["fit_stages_with_tasks_on_multiple_executors"], 1)
