from django.urls import path

from . import views

app_name = "exam_service"

urlpatterns = [
    path("exam", views.exams, name="exam-list-create"),
    path("exam/", views.exams),
    path(
        "exam/<str:exam_id>/questions",
        views.add_question,
        name="exam-add-question",
    ),
    path("exam/<str:exam_id>/questions/", views.add_question),
    path(
        "exam/<str:exam_id>/sessions/start",
        views.start_session,
        name="exam-start-session",
    ),
    path("exam/<str:exam_id>/sessions/start/", views.start_session),
    path(
        "exam/sessions/<str:attempt_id>/autosave",
        views.autosave,
        name="exam-session-autosave",
    ),
    path("exam/sessions/<str:attempt_id>/autosave/", views.autosave),
]
