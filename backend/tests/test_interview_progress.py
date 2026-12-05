"""Question progress uses durable closure decisions, not turns or proposals."""

from types import SimpleNamespace
from uuid import uuid4

from app.services import interviews


def test_progress_counts_questions_once_across_many_to_many_mappings(monkeypatch):
    def question(code, module, *controls):
        return SimpleNamespace(
            code=code,
            module=module,
            mappings=[SimpleNamespace(node_code=control) for control in controls],
        )

    kb = SimpleNamespace(
        questions=[
            question("AST-01", "Assets", "ID.AM-01", "ID.AM-02"),
            question("AST-02", "Assets", "ID.AM-02"),
            question("OUT-01", "Other", "PR.AA-03"),
        ]
    )
    monkeypatch.setattr(interviews, "load_knowledge_base", lambda *_args: kb)

    class Database:
        def execute(self, _statement):
            return SimpleNamespace(all=lambda: [])

        def scalars(self, _statement):
            # Two traces can be emitted for one question's different controls.
            return SimpleNamespace(
                all=lambda: [
                    SimpleNamespace(output={"question_code": "AST-01", "status": "implemented"}),
                    SimpleNamespace(output={"question_code": "AST-01", "status": "implemented"}),
                    SimpleNamespace(output={"question_code": "AST-02", "status": "not_assessed"}),
                ]
            )

    assessment = SimpleNamespace(organization_id=uuid4(), id=uuid4(), kb_version="csf-0.3")
    scope = [SimpleNamespace(control_code="ID.AM-01"), SimpleNamespace(control_code="ID.AM-02")]
    progress = interviews._interview_progress(Database(), assessment, scope)

    assert (progress.completed, progress.total, progress.remaining, progress.percentage) == (1, 2, 1, 50)
    assert [(item.code, item.completed) for item in progress.questions] == [
        ("AST-01", True),
        ("AST-02", False),
    ]


def test_progress_uses_question_status_in_combined_control_trace(monkeypatch):
    def question(code):
        return SimpleNamespace(
            code=code,
            module="Access",
            mappings=[SimpleNamespace(node_code="PR.AA-02")],
        )

    monkeypatch.setattr(
        interviews,
        "load_knowledge_base",
        lambda *_args: SimpleNamespace(questions=[question("ACC-01"), question("ACC-02")]),
    )

    class Database:
        def execute(self, _statement):
            return SimpleNamespace(all=lambda: [])

        def scalars(self, _statement):
            return SimpleNamespace(
                all=lambda: [
                    SimpleNamespace(output={"question_code": "ACC-01", "status": "implemented"}),
                    SimpleNamespace(
                        output={
                            "question_code": "ACC-02",
                            "status": "implemented",
                            "combined_from": [
                                {"question_code": "ACC-01", "status": "implemented"},
                                {"question_code": "ACC-02", "status": "not_assessed"},
                            ],
                        }
                    ),
                ]
            )

    assessment = SimpleNamespace(organization_id=uuid4(), id=uuid4(), kb_version="csf-0.3")
    scope = [SimpleNamespace(control_code="PR.AA-02")]
    progress = interviews._interview_progress(Database(), assessment, scope)

    assert (progress.completed, progress.total, progress.remaining, progress.percentage) == (1, 2, 1, 50)
    assert [(item.code, item.completed) for item in progress.questions] == [
        ("ACC-01", True),
        ("ACC-02", False),
    ]
