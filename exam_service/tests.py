import time
from datetime import UTC, datetime
from unittest.mock import patch

import jwt
from django.test import TestCase, override_settings

from .models import Choice, Exam, ExamSession, Question, SessionAnswer


@override_settings(JWT_SIGNING_SECRET="test-signing-secret-long-enough-32")
class ExamApiTests(TestCase):
    def setUp(self):
        now = int(time.time())
        token = jwt.encode(
            {
                "sub": "stud_2026001",
                "uid": "user-1",
                "role": "student",
                "iat": now,
                "exp": now + 3600,
            },
            "test-signing-secret-long-enough-32",
            algorithm="HS256",
        )
        self.client.defaults["HTTP_AUTHORIZATION"] = f"Bearer {token}"

    def create_exam(self, start_time=None, end_time=None):
        return Exam.objects.create(
            title="Midterm",
            term=1,
            year=2026,
            duration=60,
            passing_score=75,
            item_count=1,
            start_time=start_time or datetime(2026, 11, 25, 9, tzinfo=UTC),
            end_time=end_time or datetime(2026, 11, 25, 11, tzinfo=UTC),
            instructor_id="inst_1024",
        )

    def test_create_and_list_exam(self):
        response = self.client.post(
            "/api/v1/exam",
            data={
                "title": "Midterm",
                "description": "Distributed systems",
                "instruction": "Answer all questions",
                "term": 1,
                "year": 2026,
                "duration": 60,
                "passingScore": 75,
                "item": 100,
                "startTime": "2026-11-25T09:00:00Z",
                "endTime": "2026-11-25T11:00:00Z",
                "instructorId": "inst_1024",
                "status": "PENDING",
                "block": [1, 2],
                "yearLevel": [3],
                "specificStudentId": [424001234],
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 201)
        self.assertEqual(response.json()["status"], "PENDING")
        created_exam_id = response.json()["examId"]
        self.assertEqual(Exam.objects.get().instruction, "Answer all questions")

        response = self.client.get("/api/v1/exam")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()[0]["examId"], created_exam_id)
        self.assertEqual(response.json()[0]["duration"], 60)

    def test_add_question_start_session_and_autosave(self):
        start = datetime(2026, 11, 25, 9, tzinfo=UTC)
        end = datetime(2026, 11, 25, 11, tzinfo=UTC)
        exam = self.create_exam(start, end)

        question_response = self.client.post(
            f"/api/v1/exam/{exam.exam_id}/questions",
            data={
                "questionText": "Which protocol is stateless?",
                "questionType": "MULTIPLE_CHOICE",
                "orderNumber": 1,
                "choices": [
                    {"choiceId": "chc_1102a", "choiceText": "HTTP", "isCorrect": True},
                    {"choiceId": "chc_1106a", "choiceText": "FTP", "isCorrect": False},
                ],
            },
            content_type="application/json",
        )
        self.assertEqual(question_response.status_code, 201)
        question_id = question_response.json()["questionId"]

        now = datetime(2026, 11, 25, 9, 5, tzinfo=UTC)
        with patch("exam_service.views.timezone.now", return_value=now):
            start_response = self.client.post(
                f"/api/v1/exam/{exam.exam_id}/sessions/start",
                data={"studentId": "stud_2026001"},
                content_type="application/json",
            )
        self.assertEqual(start_response.status_code, 201)
        self.assertEqual(start_response.json()["timeRemaining"], 3600)
        attempt_id = start_response.json()["attemptId"]

        save_response = self.client.patch(
            f"/api/v1/exam/sessions/{attempt_id}/autosave",
            data={
                "timeRemaining": 2940,
                "answers": [
                    {"questionId": question_id, "selectedChoiceId": "chc_1102a"}
                ],
            },
            content_type="application/json",
        )
        self.assertEqual(save_response.status_code, 200)
        self.assertEqual(save_response.json()["status"], "IN_PROGRESS")
        session = ExamSession.objects.get(attempt_id=attempt_id)
        self.assertEqual(session.time_remaining, 2940)
        self.assertEqual(
            SessionAnswer.objects.get(attempt=session).selected_choice_id, "chc_1102a"
        )

    def test_rejects_answer_for_another_exam_question(self):
        exam = self.create_exam(
            datetime(2026, 11, 25, 9, tzinfo=UTC),
            datetime(2026, 11, 25, 11, tzinfo=UTC),
        )
        other_exam = self.create_exam(
            datetime(2026, 11, 25, 9, tzinfo=UTC),
            datetime(2026, 11, 25, 11, tzinfo=UTC),
        )
        question = Question.objects.create(
            exam=other_exam,
            question_text="Other question",
            question_type="MULTIPLE_CHOICE",
            order_number=1,
        )
        Choice.objects.create(
            choice_id="other-choice",
            question=question,
            choice_text="Choice",
            is_correct=True,
        )
        attempt = ExamSession.objects.create(
            exam=exam,
            student_id="stud_2026001",
            time_remaining=3600,
        )
        response = self.client.patch(
            f"/api/v1/exam/sessions/{attempt.attempt_id}/autosave",
            data={
                "timeRemaining": 3000,
                "answers": [
                    {
                        "questionId": question.question_id,
                        "selectedChoiceId": "other-choice",
                    }
                ],
            },
            content_type="application/json",
        )
        self.assertEqual(response.status_code, 400)
        self.assertEqual(SessionAnswer.objects.count(), 0)
        attempt.refresh_from_db()
        self.assertEqual(attempt.time_remaining, 3600)

    def test_student_cannot_start_or_save_another_students_session(self):
        exam = self.create_exam()
        start_response = self.client.post(
            f"/api/v1/exam/{exam.exam_id}/sessions/start",
            data={"studentId": "stud_other"},
            content_type="application/json",
        )
        self.assertEqual(start_response.status_code, 403)

        attempt = ExamSession.objects.create(
            exam=exam,
            student_id="stud_other",
            time_remaining=3600,
        )
        save_response = self.client.patch(
            f"/api/v1/exam/sessions/{attempt.attempt_id}/autosave",
            data={"timeRemaining": 3000, "answers": []},
            content_type="application/json",
        )
        self.assertEqual(save_response.status_code, 403)
        attempt.refresh_from_db()
        self.assertEqual(attempt.time_remaining, 3600)
