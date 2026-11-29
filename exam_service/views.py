import json

from django.db import IntegrityError, transaction
from django.http import JsonResponse
from django.utils import timezone
from django.utils.dateparse import parse_datetime
from django.views.decorators.http import require_GET, require_http_methods

from .models import (
    Choice,
    Exam,
    ExamSession,
    Question,
    SessionAnswer,
    new_id,
)


def _error(message, status):
    return JsonResponse({"error": message}, status=status)


def _json_object(request):
    try:
        data = json.loads(request.body)
    except (json.JSONDecodeError, UnicodeDecodeError):
        return None
    return data if isinstance(data, dict) else None


def _timestamp(value):
    if not isinstance(value, str):
        return None
    parsed = parse_datetime(value)
    if parsed is None or timezone.is_naive(parsed):
        return None
    return parsed


def _positive_integer(value):
    return isinstance(value, int) and not isinstance(value, bool) and value > 0


@require_http_methods(["GET", "POST"])
def exams(request):
    if request.method == "GET":
        return JsonResponse(
            [
                {
                    "examId": exam.exam_id,
                    "title": exam.title,
                    "duration": exam.duration,
                    "startTime": exam.start_time.isoformat().replace("+00:00", "Z"),
                    "endTime": exam.end_time.isoformat().replace("+00:00", "Z"),
                }
                for exam in Exam.objects.order_by("start_time", "exam_id")
            ],
            safe=False,
        )

    data = _json_object(request)
    if data is None:
        return _error("Request body must be a JSON object", 400)

    required = (
        "title",
        "term",
        "year",
        "duration",
        "passingScore",
        "item",
        "startTime",
        "endTime",
        "instructorId",
    )
    if any(key not in data for key in required):
        return _error("Missing required exam fields", 400)
    if not isinstance(data["title"], str) or not data["title"].strip():
        return _error("title must be a non-empty string", 400)
    if not isinstance(data["instructorId"], str) or not data["instructorId"].strip():
        return _error("instructorId must be a non-empty string", 400)
    for key in ("term", "year", "duration", "item"):
        if not _positive_integer(data[key]):
            return _error(f"{key} must be a positive integer", 400)
    if (
        not isinstance(data["passingScore"], int)
        or isinstance(data["passingScore"], bool)
        or not 0 <= data["passingScore"] <= 100
    ):
        return _error("passingScore must be an integer from 0 to 100", 400)

    start_time = _timestamp(data["startTime"])
    end_time = _timestamp(data["endTime"])
    if start_time is None or end_time is None or start_time >= end_time:
        return _error(
            "startTime and endTime must be valid, timezone-aware timestamps in order",
            400,
        )

    for key in ("block", "yearLevel", "specificStudentId"):
        if key in data and not isinstance(data[key], list):
            return _error(f"{key} must be an array", 400)
    if "status" in data and (
        not isinstance(data["status"], str) or not data["status"].strip()
    ):
        return _error("status must be a non-empty string", 400)
    for key in ("description", "instruction"):
        if key in data and not isinstance(data[key], str):
            return _error(f"{key} must be a string", 400)

    exam = Exam.objects.create(
        title=data["title"].strip(),
        description=data.get("description", ""),
        instruction=data.get("instruction", ""),
        term=data["term"],
        year=data["year"],
        duration=data["duration"],
        passing_score=data["passingScore"],
        item_count=data["item"],
        start_time=start_time,
        end_time=end_time,
        instructor_id=data["instructorId"].strip(),
        status=data.get("status", "PENDING"),
        block=data.get("block", []),
        year_level=data.get("yearLevel", []),
        specific_student_id=data.get("specificStudentId", []),
    )
    return JsonResponse(
        {
            "examId": exam.exam_id,
            "title": exam.title,
            "createdAt": exam.created_at.isoformat().replace("+00:00", "Z"),
            "status": exam.status,
        },
        status=201,
    )


@require_http_methods(["POST"])
def add_question(request, exam_id):
    data = _json_object(request)
    if data is None:
        return _error("Request body must be a JSON object", 400)
    exam = Exam.objects.filter(exam_id=exam_id).first()
    if exam is None:
        return _error("Exam not found", 404)

    question_text = data.get("questionText")
    question_type = data.get("questionType")
    order_number = data.get("orderNumber")
    choices = data.get("choices", [])
    if not isinstance(question_text, str) or not question_text.strip():
        return _error("questionText must be a non-empty string", 400)
    if not isinstance(question_type, str) or not question_type.strip():
        return _error("questionType must be a non-empty string", 400)
    if not _positive_integer(order_number):
        return _error("orderNumber must be a positive integer", 400)
    if not isinstance(choices, list):
        return _error("choices must be an array", 400)
    if question_type == "MULTIPLE_CHOICE" and not choices:
        return _error("MULTIPLE_CHOICE questions require choices", 400)

    choice_ids = set()
    for choice in choices:
        if not isinstance(choice, dict):
            return _error("Each choice must be an object", 400)
        choice_id = choice.get("choiceId")
        choice_text = choice.get("choiceText")
        if not isinstance(choice_id, str) or not choice_id.strip():
            return _error("Each choice requires a non-empty choiceId", 400)
        if not isinstance(choice_text, str) or not choice_text.strip():
            return _error("Each choice requires a non-empty choiceText", 400)
        if not isinstance(choice.get("isCorrect"), bool):
            return _error("Each choice requires a boolean isCorrect", 400)
        if choice_id in choice_ids:
            return _error("choiceId values must be unique", 400)
        choice_ids.add(choice_id)

    try:
        with transaction.atomic():
            question = Question.objects.create(
                question_id=new_id("qst"),
                exam=exam,
                question_text=question_text.strip(),
                question_type=question_type.strip(),
                order_number=order_number,
            )
            Choice.objects.bulk_create(
                [
                    Choice(
                        choice_id=choice["choiceId"],
                        question=question,
                        choice_text=choice["choiceText"].strip(),
                        is_correct=choice["isCorrect"],
                    )
                    for choice in choices
                ]
            )
    except IntegrityError:
        return _error(
            "A question with this orderNumber or choiceId already exists", 409
        )

    return JsonResponse(
        {
            "questionId": question.question_id,
            "examId": exam.exam_id,
            "orderNumber": question.order_number,
        },
        status=201,
    )


@require_http_methods(["POST"])
def start_session(request, exam_id):
    data = _json_object(request)
    if data is None:
        return _error("Request body must be a JSON object", 400)
    student_id = data.get("studentId")
    if not isinstance(student_id, (str, int)) or isinstance(student_id, bool):
        return _error("studentId must be a string or integer", 400)
    student_id = str(student_id).strip()
    if not student_id:
        return _error("studentId must not be empty", 400)
    if student_id != request.user_code:
        return _error("studentId must match the authenticated user", 403)

    exam = Exam.objects.filter(exam_id=exam_id).first()
    if exam is None:
        return _error("Exam not found", 404)
    now = timezone.now()
    if now < exam.start_time or now > exam.end_time:
        return _error("The exam is not currently available", 409)

    attempt = ExamSession.objects.create(
        exam=exam,
        student_id=student_id,
        started_at=now,
        time_remaining=exam.duration * 60,
    )
    return JsonResponse(
        {
            "attemptId": attempt.attempt_id,
            "examId": exam.exam_id,
            "startedAt": attempt.started_at.isoformat().replace("+00:00", "Z"),
            "timeRemaining": attempt.time_remaining,
            "status": attempt.status,
        },
        status=201,
    )


@require_http_methods(["PATCH"])
def autosave(request, attempt_id):
    data = _json_object(request)
    if data is None:
        return _error("Request body must be a JSON object", 400)
    time_remaining = data.get("timeRemaining")
    answers = data.get("answers")
    if (
        not isinstance(time_remaining, int)
        or isinstance(time_remaining, bool)
        or time_remaining < 0
    ):
        return _error("timeRemaining must be a non-negative integer", 400)
    if not isinstance(answers, list):
        return _error("answers must be an array", 400)

    attempt = (
        ExamSession.objects.select_related("exam").filter(attempt_id=attempt_id).first()
    )
    if attempt is None:
        return _error("Test session not found", 404)
    if attempt.student_id != request.user_code:
        return _error("Test session does not belong to the authenticated user", 403)
    if attempt.status != "IN_PROGRESS":
        return _error("Test session is not in progress", 409)
    if time_remaining > attempt.exam.duration * 60:
        return _error("timeRemaining exceeds the exam duration", 400)

    parsed_answers = []
    seen_question_ids = set()
    for answer in answers:
        if not isinstance(answer, dict):
            return _error("Each answer must be an object", 400)
        question_id = answer.get("questionId")
        choice_id = answer.get("selectedChoiceId")
        if not isinstance(question_id, str) or not question_id:
            return _error("Each answer requires a questionId", 400)
        if not isinstance(choice_id, str) or not choice_id:
            return _error("Each answer requires a selectedChoiceId", 400)
        if question_id in seen_question_ids:
            return _error("Only one answer per question is allowed", 400)
        seen_question_ids.add(question_id)

        question = Question.objects.filter(
            question_id=question_id, exam=attempt.exam
        ).first()
        if question is None:
            return _error(f"Question {question_id} does not belong to this exam", 400)
        if not Choice.objects.filter(choice_id=choice_id, question=question).exists():
            return _error(
                f"Choice {choice_id} does not belong to question {question_id}", 400
            )
        parsed_answers.append((question, choice_id))

    saved_at = timezone.now()
    with transaction.atomic():
        attempt.time_remaining = time_remaining
        attempt.save(update_fields=["time_remaining"])
        for question, choice_id in parsed_answers:
            SessionAnswer.objects.update_or_create(
                attempt=attempt,
                question=question,
                defaults={"selected_choice_id": choice_id},
            )

    return JsonResponse(
        {
            "attemptId": attempt.attempt_id,
            "savedAt": saved_at.isoformat().replace("+00:00", "Z"),
            "status": attempt.status,
        }
    )


@require_GET
def health_check(request):
    return JsonResponse(
        {
            "status": "UP",
            "service": "Exam Service",
            "timestamp": timezone.now().strftime("%Y-%m-%dT%H:%M:%SZ"),
        },
        status=200,
    )
