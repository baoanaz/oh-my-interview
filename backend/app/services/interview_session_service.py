"""文字面试基础闭环服务"""

import json
from collections import defaultdict
from uuid import uuid4

from app.core.errors import BusinessError, ErrorCode
from app.models.interview import InterviewAnswerEntity, InterviewSessionEntity
from app.repositories.interview_repository import (
    InterviewAnswerRepository,
    InterviewSessionRepository,
)
from app.repositories.resume_repository import ResumeRepository
from app.schemas.interview import (
    AnswerDetailDTO,
    CategoryScore,
    CreateInterviewRequest,
    CurrentQuestionResponse,
    InterviewDetailDTO,
    InterviewQuestionDTO,
    InterviewReportDTO,
    InterviewSessionDTO,
    QuestionEvaluation,
    ReferenceAnswer,
    SessionListItemDTO,
    SubmitAnswerRequest,
    SubmitAnswerResponse,
)
from app.schemas.skill import CategoryDTO, SkillDTO
from app.services.skill_service import SkillService


class InterviewSessionService:
    DEFAULT_SKILL_ID = "java-backend"
    DEFAULT_DIFFICULTY = "mid"
    GENERIC_FALLBACK_QUESTIONS = (
        ("请描述一个你主导解决的技术难题，你的分析思路是什么？", "GENERAL", "综合能力"),
        ("你在做技术方案选型时，通常考虑哪些因素？请举例说明。", "GENERAL", "综合能力"),
        ("请分享一次你处理线上故障的经历，从发现到修复的完整过程。", "GENERAL", "综合能力"),
        ("你如何保证代码质量？介绍你实践过的有效手段。", "GENERAL", "综合能力"),
        ("描述一个你做过的技术优化案例，优化的动机、方案和效果。", "GENERAL", "综合能力"),
        ("你在团队协作中遇到过最大的分歧是什么？如何解决的？", "GENERAL", "综合能力"),
    )

    def __init__(
        self,
        session_repository: InterviewSessionRepository,
        answer_repository: InterviewAnswerRepository,
        resume_repository: ResumeRepository,
        skill_service: SkillService,
    ) -> None:
        self.session_repository = session_repository
        self.answer_repository = answer_repository
        self.resume_repository = resume_repository
        self.skill_service = skill_service

    def list_sessions(self) -> list[SessionListItemDTO]:
        return [self._to_list_item(entity) for entity in self.session_repository.list_all()]

    def create_session(self, request: CreateInterviewRequest) -> InterviewSessionDTO:
        if request.resumeId is not None and not request.forceCreate:
            unfinished = self.session_repository.find_unfinished_by_resume_id(request.resumeId)
            if unfinished is not None:
                return self._to_session_dto(unfinished)

        skill_id = request.skillId or self.DEFAULT_SKILL_ID
        difficulty = request.difficulty or self.DEFAULT_DIFFICULTY
        resume_text = self._resolve_resume_text(request.resumeId, request.resumeText)
        questions = self._generate_fallback_questions(request, skill_id)
        session_id = uuid4().hex[:16]
        entity = InterviewSessionEntity(
            session_id=session_id,
            skill_id=skill_id,
            difficulty=difficulty,
            resume_id=request.resumeId,
            resume_text=resume_text,
            total_questions=len(questions),
            current_question_index=0,
            status="CREATED",
            questions_json=self._dump_questions(questions),
            llm_provider=request.llmProvider or "default",
        )
        self.session_repository.save(entity)
        return self._to_session_dto(entity)

    def get_session(self, session_id: str) -> InterviewSessionDTO:
        return self._to_session_dto(self._get_entity(session_id))

    def find_unfinished_session_or_throw(self, resume_id: int) -> InterviewSessionDTO:
        entity = self.session_repository.find_unfinished_by_resume_id(resume_id)
        if entity is None:
            raise BusinessError(
                ErrorCode.INTERVIEW_SESSION_NOT_FOUND,
                "未找到未完成的面试会话",
            )
        return self._to_session_dto(entity)

    def get_current_question(self, session_id: str) -> CurrentQuestionResponse:
        entity = self._get_entity(session_id)
        questions = self._load_questions_with_answers(entity)
        if entity.current_question_index >= len(questions):
            return CurrentQuestionResponse(completed=True, message="所有问题已回答完毕")

        if entity.status == "CREATED":
            self.session_repository.update_status(entity, "IN_PROGRESS")

        return CurrentQuestionResponse(
            completed=False,
            question=questions[entity.current_question_index],
        )

    def submit_answer(self, request: SubmitAnswerRequest) -> SubmitAnswerResponse:
        entity = self._get_entity(request.sessionId)
        questions = self._load_questions_with_answers(entity)
        question = self._get_question_or_throw(questions, request.questionIndex)
        questions[request.questionIndex] = question.model_copy(
            update={"userAnswer": request.answer}
        )
        self.answer_repository.save_answer(
            entity,
            question_index=request.questionIndex,
            question=question.question,
            category=question.category,
            user_answer=request.answer,
            score=0,
            feedback=None,
        )
        self.session_repository.update_questions_json(entity, self._dump_questions(questions))

        new_index = request.questionIndex + 1
        has_next = new_index < len(questions)
        self.session_repository.update_current_question_index(entity, new_index)
        self.session_repository.update_status(
            entity,
            "IN_PROGRESS" if has_next else "COMPLETED",
            completed=not has_next,
        )
        if not has_next:
            self.session_repository.update_evaluate_status(entity, "PENDING")

        return SubmitAnswerResponse(
            hasNextQuestion=has_next,
            nextQuestion=questions[new_index] if has_next else None,
            currentIndex=new_index,
            totalQuestions=len(questions),
        )

    def save_answer(self, request: SubmitAnswerRequest) -> None:
        entity = self._get_entity(request.sessionId)
        questions = self._load_questions_with_answers(entity)
        question = self._get_question_or_throw(questions, request.questionIndex)
        questions[request.questionIndex] = question.model_copy(
            update={"userAnswer": request.answer}
        )
        self.answer_repository.save_answer(
            entity,
            question_index=request.questionIndex,
            question=question.question,
            category=question.category,
            user_answer=request.answer,
            score=0,
            feedback=None,
        )
        self.session_repository.update_questions_json(entity, self._dump_questions(questions))
        if entity.status == "CREATED":
            self.session_repository.update_status(entity, "IN_PROGRESS")

    def complete_interview(self, session_id: str) -> None:
        entity = self._get_entity(session_id)
        if entity.status in {"COMPLETED", "EVALUATED"}:
            raise BusinessError(ErrorCode.INTERVIEW_ALREADY_COMPLETED)
        self.session_repository.update_status(entity, "COMPLETED", completed=True)
        self.session_repository.update_evaluate_status(entity, "PENDING")

    def generate_report(self, session_id: str) -> InterviewReportDTO:
        entity = self._get_entity(session_id)
        if entity.status not in {"COMPLETED", "EVALUATED"}:
            raise BusinessError(
                ErrorCode.INTERVIEW_NOT_COMPLETED,
                "面试尚未完成，无法生成报告",
            )

        questions = self._load_questions_with_answers(entity)
        report = self._build_report(entity.session_id, questions)
        self._save_report(entity, report)
        return report

    def get_interview_detail(self, session_id: str) -> InterviewDetailDTO:
        entity = self._get_entity(session_id, with_answers=True)
        questions = self._load_questions_with_answers(entity)
        answers_by_index = {answer.question_index: answer for answer in entity.answers}
        return InterviewDetailDTO(
            id=entity.id,
            sessionId=entity.session_id,
            totalQuestions=entity.total_questions,
            status=entity.status,
            evaluateStatus=entity.evaluate_status,
            evaluateError=entity.evaluate_error,
            overallScore=entity.overall_score,
            overallFeedback=entity.overall_feedback,
            createdAt=entity.created_at,
            completedAt=entity.completed_at,
            questions=questions,
            strengths=self._load_json_list(entity.strengths_json),
            improvements=self._load_json_list(entity.improvements_json),
            referenceAnswers=[
                ReferenceAnswer(**item)
                for item in self._load_json_list(entity.reference_answers_json)
            ],
            answers=[
                self._to_answer_detail(question, answers_by_index.get(question.questionIndex))
                for question in questions
            ],
        )

    def delete_interview(self, session_id: str) -> None:
        if not self.session_repository.delete(session_id):
            raise BusinessError(ErrorCode.INTERVIEW_SESSION_NOT_FOUND)

    def export_interview_pdf(self, session_id: str) -> bytes:
        detail = self.get_interview_detail(session_id)
        body = (
            "%PDF-1.4\n"
            "1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n"
            "2 0 obj << /Type /Pages /Count 0 >> endobj\n"
            f"% Interview report placeholder for {detail.sessionId}\n"
            "%%EOF\n"
        )
        return body.encode("utf-8")

    def _get_entity(
        self,
        session_id: str,
        *,
        with_answers: bool = False,
    ) -> InterviewSessionEntity:
        entity = (
            self.session_repository.get_with_answers(session_id)
            if with_answers
            else self.session_repository.get_by_session_id(session_id)
        )
        if entity is None:
            raise BusinessError(ErrorCode.INTERVIEW_SESSION_NOT_FOUND)
        return entity

    def _resolve_resume_text(self, resume_id: int | None, request_resume_text: str | None) -> str:
        if request_resume_text and request_resume_text.strip():
            return request_resume_text
        if resume_id is None:
            return ""
        resume = self.resume_repository.find_by_id(resume_id)
        return resume.resume_text if resume and resume.resume_text else ""

    def _generate_fallback_questions(
        self,
        request: CreateInterviewRequest,
        skill_id: str,
    ) -> list[InterviewQuestionDTO]:
        skill = self._resolve_skill(skill_id, request.customCategories, request.jdText)
        categories = skill.categories if skill else []
        if categories:
            allocation = self.skill_service.calculate_allocation_for_categories(
                categories,
                request.questionCount,
            )
            selected = self._expand_categories(categories, allocation, request.questionCount)
            return [
                InterviewQuestionDTO(
                    questionIndex=index,
                    question=f"请谈谈你在\"{category.label}\"方向的技术理解和实践经验。",
                    type=category.key,
                    category=category.label,
                    topicSummary=category.label,
                )
                for index, category in enumerate(selected)
            ]

        fallback = list(self.GENERIC_FALLBACK_QUESTIONS)
        questions: list[InterviewQuestionDTO] = []
        for index in range(request.questionCount):
            question, q_type, category = fallback[index % len(fallback)]
            questions.append(
                InterviewQuestionDTO(
                    questionIndex=index,
                    question=question,
                    type=q_type,
                    category=category,
                    topicSummary=category,
                )
            )
        return questions

    def _resolve_skill(
        self,
        skill_id: str,
        custom_categories: list[CategoryDTO] | None,
        jd_text: str | None,
    ) -> SkillDTO:
        if skill_id == self.skill_service.CUSTOM_SKILL_ID and custom_categories:
            return self.skill_service.build_custom_skill(custom_categories, jd_text or "")
        return self.skill_service.get_skill(skill_id)

    @staticmethod
    def _expand_categories(
        categories: list[CategoryDTO],
        allocation: dict[str, int],
        question_count: int,
    ) -> list[CategoryDTO]:
        selected: list[CategoryDTO] = []
        category_by_key = {category.key: category for category in categories}
        for category in categories:
            selected.extend([category] * allocation.get(category.key, 0))
        index = 0
        while len(selected) < question_count and categories:
            selected.append(categories[index % len(categories)])
            index += 1
        return [
            category_by_key.get(category.key, category)
            for category in selected[:question_count]
        ]

    def _load_questions_with_answers(
        self,
        entity: InterviewSessionEntity,
    ) -> list[InterviewQuestionDTO]:
        questions = self._load_questions(entity.questions_json)
        answers = self.answer_repository.list_by_session_id(entity.id)
        answers_by_index = {answer.question_index: answer for answer in answers}
        result: list[InterviewQuestionDTO] = []
        for question in questions:
            answer = answers_by_index.get(question.questionIndex)
            if answer is None:
                result.append(question)
                continue
            result.append(
                question.model_copy(
                    update={
                        "userAnswer": answer.user_answer,
                        "score": answer.score,
                        "feedback": answer.feedback,
                    }
                )
            )
        return result

    @staticmethod
    def _load_questions(raw: str) -> list[InterviewQuestionDTO]:
        try:
            items = json.loads(raw)
        except json.JSONDecodeError:
            raise BusinessError(ErrorCode.INTERNAL_ERROR, "面试题目数据损坏") from None
        return [InterviewQuestionDTO(**item) for item in items]

    @staticmethod
    def _dump_questions(questions: list[InterviewQuestionDTO]) -> str:
        return json.dumps(
            [question.model_dump(mode="json") for question in questions],
            ensure_ascii=False,
        )

    @staticmethod
    def _get_question_or_throw(
        questions: list[InterviewQuestionDTO],
        question_index: int,
    ) -> InterviewQuestionDTO:
        if question_index < 0 or question_index >= len(questions):
            raise BusinessError(
                ErrorCode.INTERVIEW_QUESTION_NOT_FOUND,
                f"无效的问题索引: {question_index}",
            )
        return questions[question_index]

    def _build_report(
        self,
        session_id: str,
        questions: list[InterviewQuestionDTO],
    ) -> InterviewReportDTO:
        question_details: list[QuestionEvaluation] = []
        reference_answers: list[ReferenceAnswer] = []
        score_by_category: dict[str, list[int]] = defaultdict(list)

        for question in questions:
            score = self._score_answer(question.userAnswer)
            feedback = self._feedback_for_score(score)
            category = question.category or "综合能力"
            score_by_category[category].append(score)
            question_details.append(
                QuestionEvaluation(
                    questionIndex=question.questionIndex,
                    question=question.question,
                    category=category,
                    userAnswer=question.userAnswer,
                    score=score,
                    feedback=feedback,
                )
            )
            reference_answers.append(
                ReferenceAnswer(
                    questionIndex=question.questionIndex,
                    question=question.question,
                    referenceAnswer=f"参考思路：围绕{category}说明核心概念、真实项目实践、权衡取舍和复盘结果。",
                    keyPoints=["概念准确", "结合实践", "说明权衡", "复盘改进"],
                )
            )

        overall_score = (
            round(sum(item.score for item in question_details) / len(question_details))
            if question_details
            else 0
        )
        category_scores = [
            CategoryScore(
                category=category,
                score=round(sum(scores) / len(scores)),
                questionCount=len(scores),
            )
            for category, scores in score_by_category.items()
        ]
        return InterviewReportDTO(
            sessionId=session_id,
            totalQuestions=len(questions),
            overallScore=overall_score,
            categoryScores=category_scores,
            questionDetails=question_details,
            overallFeedback=self._overall_feedback(overall_score),
            strengths=["回答已完成，可继续补充更多项目细节"] if overall_score >= 60 else [],
            improvements=["建议补充问题背景、个人动作、技术取舍和量化结果"],
            referenceAnswers=reference_answers,
        )

    def _save_report(
        self,
        entity: InterviewSessionEntity,
        report: InterviewReportDTO,
    ) -> None:
        entity.overall_score = report.overallScore
        entity.overall_feedback = report.overallFeedback
        entity.strengths_json = json.dumps(report.strengths, ensure_ascii=False)
        entity.improvements_json = json.dumps(report.improvements, ensure_ascii=False)
        entity.reference_answers_json = json.dumps(
            [item.model_dump(mode="json") for item in report.referenceAnswers],
            ensure_ascii=False,
        )
        questions = self._load_questions_with_answers(entity)
        question_by_index = {question.questionIndex: question for question in questions}
        reference_by_index = {
            reference.questionIndex: reference for reference in report.referenceAnswers
        }
        for evaluation in report.questionDetails:
            question = question_by_index[evaluation.questionIndex]
            reference = reference_by_index[evaluation.questionIndex]
            self.answer_repository.save_answer(
                entity,
                question_index=evaluation.questionIndex,
                question=evaluation.question,
                category=evaluation.category,
                user_answer=evaluation.userAnswer,
                score=evaluation.score,
                feedback=evaluation.feedback,
                reference_answer=reference.referenceAnswer,
                key_points_json=json.dumps(reference.keyPoints, ensure_ascii=False),
            )
        self.session_repository.update_status(entity, "EVALUATED", completed=True)
        self.session_repository.update_evaluate_status(entity, "COMPLETED")

    @staticmethod
    def _score_answer(answer: str | None) -> int:
        if not answer or not answer.strip():
            return 0
        normalized = answer.strip()
        if normalized in {"不知道", "不会", "不清楚"}:
            return 20
        return min(90, 60 + len(normalized) // 5)

    @staticmethod
    def _feedback_for_score(score: int) -> str:
        if score >= 80:
            return "回答较充分，建议继续补充可量化结果。"
        if score >= 60:
            return "回答覆盖了基本要点，建议增加真实项目细节和技术取舍。"
        if score > 0:
            return "回答偏简略，建议按背景、动作、结果的结构展开。"
        return "未作答，建议补充完整回答。"

    @staticmethod
    def _overall_feedback(score: int) -> str:
        if score >= 80:
            return "整体表现较好，回答具备一定完整度。"
        if score >= 60:
            return "整体达到基础要求，但项目细节、权衡分析和量化结果仍需加强。"
        return "当前回答信息不足，建议重新梳理核心经历后再练习。"

    @staticmethod
    def _load_json_list(raw: str | None) -> list:
        if not raw:
            return []
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            return []
        return value if isinstance(value, list) else []

    def _to_session_dto(self, entity: InterviewSessionEntity) -> InterviewSessionDTO:
        questions = self._load_questions_with_answers(entity)
        return InterviewSessionDTO(
            sessionId=entity.session_id,
            resumeText=entity.resume_text or "",
            totalQuestions=len(questions),
            currentQuestionIndex=entity.current_question_index,
            questions=questions,
            status=entity.status,
        )

    @staticmethod
    def _to_list_item(entity: InterviewSessionEntity) -> SessionListItemDTO:
        return SessionListItemDTO(
            sessionId=entity.session_id,
            skillId=entity.skill_id,
            difficulty=entity.difficulty,
            resumeId=entity.resume_id,
            totalQuestions=entity.total_questions,
            status=entity.status,
            evaluateStatus=entity.evaluate_status,
            evaluateError=entity.evaluate_error,
            overallScore=entity.overall_score,
            createdAt=entity.created_at,
            completedAt=entity.completed_at,
        )

    @staticmethod
    def _to_answer_detail(
        question: InterviewQuestionDTO,
        answer: InterviewAnswerEntity | None,
    ) -> AnswerDetailDTO:
        if answer is None:
            return AnswerDetailDTO(
                questionIndex=question.questionIndex,
                question=question.question,
                category=question.category,
                userAnswer=None,
                score=question.score or 0,
                feedback=question.feedback,
            )
        key_points = InterviewSessionService._load_json_list(answer.key_points_json)
        return AnswerDetailDTO(
            questionIndex=answer.question_index,
            question=answer.question,
            category=answer.category,
            userAnswer=answer.user_answer,
            score=answer.score,
            feedback=answer.feedback,
            referenceAnswer=answer.reference_answer,
            keyPoints=key_points,
            answeredAt=answer.answered_at,
        )
