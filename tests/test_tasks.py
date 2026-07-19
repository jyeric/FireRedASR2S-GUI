import unittest

from fireredasr_gui.domain.tasks import TaskRecord, TaskResult, TaskStatus


class TaskTests(unittest.TestCase):
    def test_happy_path_state_transitions(self):
        task = TaskRecord("sample.wav")
        task.transition(TaskStatus.RUNNING)
        task.result = TaskResult(text="hello")
        task.transition(TaskStatus.COMPLETED)
        self.assertEqual(task.progress, 100)
        self.assertEqual(task.result.text, "hello")

    def test_invalid_transition_is_rejected(self):
        task = TaskRecord("sample.wav")
        with self.assertRaises(ValueError):
            task.transition(TaskStatus.COMPLETED)

    def test_failed_task_can_be_requeued(self):
        task = TaskRecord("sample.wav")
        task.transition(TaskStatus.RUNNING)
        task.transition(TaskStatus.FAILED)
        task.error = "failure"
        task.transition(TaskStatus.QUEUED)
        self.assertEqual(task.status, TaskStatus.QUEUED)
        self.assertEqual(task.error, "")


if __name__ == "__main__":
    unittest.main()
