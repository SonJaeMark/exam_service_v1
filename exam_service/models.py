import uuid

from django.db import models
from django.utils import timezone


def new_id(prefix):
    return f"{prefix}_{uuid.uuid4().hex[:12]}"


def new_exam_id():
    return new_id("exm")


def new_question_id():
    return new_id("qst")


def new_attempt_id():
    return new_id("att")


class Exam(models.Model):
    exam_id = models.CharField(primary_key=True, max_length=32, default=new_exam_id)
    title = models.CharField(max_length=255)
    description = models.TextField(blank=True, default="")
    instruction = models.TextField(blank=True, default="")
    term = models.PositiveSmallIntegerField()
    year = models.PositiveSmallIntegerField()
    duration = models.PositiveIntegerField()
    passing_score = models.PositiveSmallIntegerField()
    item_count = models.PositiveIntegerField()
    start_time = models.DateTimeField()
    end_time = models.DateTimeField()
    instructor_id = models.CharField(max_length=100)
    status = models.CharField(max_length=32, default="PENDING")
    block = models.JSONField(default=list)
    year_level = models.JSONField(default=list)
    specific_student_id = models.JSONField(default=list)
    created_at = models.DateTimeField(default=timezone.now, editable=False)


class Question(models.Model):
    question_id = models.CharField(
        primary_key=True, max_length=32, default=new_question_id
    )
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="questions")
    question_text = models.TextField()
    question_type = models.CharField(max_length=50)
    order_number = models.PositiveIntegerField()

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("exam", "order_number"), name="unique_exam_question_order"
            )
        ]


class Choice(models.Model):
    choice_id = models.CharField(primary_key=True, max_length=100)
    question = models.ForeignKey(
        Question, on_delete=models.CASCADE, related_name="choices"
    )
    choice_text = models.TextField()
    is_correct = models.BooleanField(default=False)


class ExamSession(models.Model):
    attempt_id = models.CharField(
        primary_key=True, max_length=32, default=new_attempt_id
    )
    exam = models.ForeignKey(Exam, on_delete=models.CASCADE, related_name="sessions")
    student_id = models.CharField(max_length=100)
    started_at = models.DateTimeField(default=timezone.now, editable=False)
    time_remaining = models.PositiveIntegerField()
    status = models.CharField(max_length=32, default="IN_PROGRESS")


class SessionAnswer(models.Model):
    attempt = models.ForeignKey(
        ExamSession, on_delete=models.CASCADE, related_name="answers"
    )
    question = models.ForeignKey(Question, on_delete=models.CASCADE)
    selected_choice_id = models.CharField(max_length=100)

    class Meta:
        constraints = [
            models.UniqueConstraint(
                fields=("attempt", "question"), name="unique_attempt_question_answer"
            )
        ]
