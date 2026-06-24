"""语音面试基础闭环服务"""

import json
from datetime import UTC, datetime

from app.core.errors import BusinessError, ErrorCode
from app.models.voice_interview import (
    VoiceInterviewEvaluationEntity,
    VoiceInterviewMessageEntity,
    VoiceInterviewSessionEntity,
)
from app.repositories.voice_interview_repository import (
    VoiceInterviewEvaluationRepository,
    VoiceInterviewMessageRepository,
    VoiceInterviewSessionRepository,
)
from app.schemas.voice_interview import (
    CreateVoiceSessionRequest,
    VoiceAnswerDetail,
    VoiceEvaluationDetail,
    VoiceEvaluationStatusResponse,
    VoiceInterviewMessageDTO,
    VoiceSessionMeta,
    VoiceSessionResponse,
)


class VoiceInterviewService:
    DEFAULT_USER_ID = "default"
    DEFAULT_SKILL_ID = "java-backend"
    DEFAULT_DIFFICULTY = "mid"
    VALID_STATUSES = {"IN_PROGRESS", "PAUSED", "COMPLETED", "FAILED"}
    VALID_PHASES = {"INTRO", "TECH", "PROJECT", "HR", "COMPLETED"}

    def __init__(
        self,
        session_repository: VoiceInterviewSessionRepository,
        message_repository: VoiceInterviewMessageRepository,
        evaluation_repository: VoiceInterviewEvaluationRepository,
    ) -> None:
        self.session_repository = session_repository
        self.message_repository = message_repository
        self.evaluation_repository = evaluation_repository

    def create_session(self, request: CreateVoiceSessionRequest) -> VoiceSessionResponse:
        skill_id = (request.skillId or self.DEFAULT_SKILL_ID).strip()
        role_type = (request.roleType or skill_id).strip()
        entity = VoiceInterviewSessionEntity(
            user_id=self.DEFAULT_USER_ID,
            role_type=role_type,
            skill_id=skill_id,
            difficulty=request.difficulty or self.DEFAULT_DIFFICULTY,
            custom_jd_text=request.customJdText,
            resume_id=request.resumeId,
            intro_enabled=bool(request.introEnabled),
            tech_enabled=request.techEnabled is not False,
            project_enabled=request.projectEnabled is not False,
            hr_enabled=request.hrEnabled is not False,
            llm_provider=request.llmProvider,
            current_phase=self._determine_first_phase(request),
            status="IN_PROGRESS",
            planned_duration=request.plannedDuration or 30,
        )
        return self._to_session_response(self.session_repository.save(entity))

    def get_session(self, session_id: int) -> VoiceSessionResponse:
        return self._to_session_response(self._get_entity(session_id))

    def end_session(self, session_id: int) -> None:
        entity = self._get_entity(session_id)
        now = datetime.now(UTC)
        entity.end_time = now
        entity.current_phase = "COMPLETED"
        entity.status = "COMPLETED"
        entity.updated_at = now
        entity.actual_duration = self._duration_seconds(entity.start_time, now)
        if entity.evaluate_status is None:
            entity.evaluate_status = "PENDING"
            entity.evaluate_error = None
        self.session_repository.save(entity)

    def pause_session(self, session_id: int, reason: str | None = None) -> None:
        entity = self._get_entity(session_id)
        if entity.status != "IN_PROGRESS":
            raise BusinessError(
                ErrorCode.BAD_REQUEST,
                f"会话状态为 {entity.status}，无法暂停",
            )
        now = datetime.now(UTC)
        entity.status = "PAUSED"
        entity.paused_at = now
        entity.updated_at = now
        self.session_repository.save(entity)

    def resume_session(self, session_id: int) -> VoiceSessionResponse:
        entity = self._get_entity(session_id)
        if entity.status != "PAUSED":
            raise BusinessError(
                ErrorCode.BAD_REQUEST,
                f"会话状态为 {entity.status}，无法恢复",
            )
        now = datetime.now(UTC)
        entity.status = "IN_PROGRESS"
        entity.resumed_at = now
        entity.updated_at = now
        return self._to_session_response(self.session_repository.save(entity))

    def get_all_sessions(
        self,
        user_id: str | None,
        status: str | None,
    ) -> list[VoiceSessionMeta]:
        normalized_status = self._normalize_status(status) if status else None
        entities = self.session_repository.list_by_user(
            user_id or self.DEFAULT_USER_ID,
            normalized_status,
        )
        return [self._to_session_meta(entity) for entity in entities]

    def delete_session(self, session_id: int) -> None:
        if not self.session_repository.exists_by_id(session_id):
            raise BusinessError(
                ErrorCode.VOICE_SESSION_NOT_FOUND,
                f"会话不存在: {session_id}",
            )
        self.evaluation_repository.delete_by_session_id(session_id)
        self.message_repository.delete_by_session_id(session_id)
        self.session_repository.delete(session_id)

    def get_messages(self, session_id: int) -> list[VoiceInterviewMessageDTO]:
        self._get_entity(session_id)
        return [
            self._to_message_dto(message)
            for message in self.message_repository.list_by_session_id(session_id)
        ]

    def save_message(
        self,
        session_id: int,
        *,
        user_text: str | None,
        ai_text: str | None,
    ) -> VoiceInterviewMessageDTO | None:
        entity = self._get_entity(session_id)
        normalized_user = self._trim_to_none(user_text)
        normalized_ai = self._trim_to_none(ai_text)

        answer_attached = False
        if normalized_user:
            latest_question = self.message_repository.find_latest_unanswered_question(session_id)
            if latest_question is not None:
                latest_question.user_recognized_text = normalized_user
                latest_question.timestamp = datetime.now(UTC)
                self.message_repository.save(latest_question)
                answer_attached = True

        if normalized_ai is None and answer_attached:
            return None
        if normalized_ai is None and normalized_user is None:
            return None

        message = VoiceInterviewMessageEntity(
            session_id=session_id,
            message_type="DIALOGUE",
            phase=entity.current_phase,
            user_recognized_text=normalized_user if not answer_attached else None,
            ai_generated_text=normalized_ai,
            sequence_num=self.message_repository.count_by_session_id(session_id) + 1,
        )
        return self._to_message_dto(self.message_repository.save(message))

    def start_phase(self, session_id: int, phase: str) -> VoiceSessionResponse:
        normalized_phase = phase.upper()
        if normalized_phase not in self.VALID_PHASES:
            raise BusinessError(ErrorCode.BAD_REQUEST, f"无效的面试阶段: {phase}")
        entity = self._get_entity(session_id)
        entity.current_phase = normalized_phase
        entity.updated_at = datetime.now(UTC)
        return self._to_session_response(self.session_repository.save(entity))

    def get_evaluation_status(self, session_id: int) -> VoiceEvaluationStatusResponse:
        entity = self._get_entity(session_id)
        if entity.evaluate_status == "COMPLETED":
            evaluation = self.evaluation_repository.find_by_session_id(session_id)
            return VoiceEvaluationStatusResponse(
                evaluateStatus="COMPLETED",
                evaluateError=entity.evaluate_error,
                evaluation=self._to_evaluation_detail(evaluation) if evaluation else None,
            )

        if entity.status == "COMPLETED":
            return self.generate_evaluation(session_id)

        return VoiceEvaluationStatusResponse(
            evaluateStatus=entity.evaluate_status,
            evaluateError=entity.evaluate_error,
            evaluation=None,
        )

    def generate_evaluation(self, session_id: int) -> VoiceEvaluationStatusResponse:
        entity = self._get_entity(session_id)
        existing = self.evaluation_repository.find_by_session_id(session_id)
        if existing is not None and entity.evaluate_status == "COMPLETED":
            return VoiceEvaluationStatusResponse(
                evaluateStatus="COMPLETED",
                evaluateError=None,
                evaluation=self._to_evaluation_detail(existing),
            )

        detail = self._build_evaluation_detail(entity)
        evaluation = existing or VoiceInterviewEvaluationEntity(session_id=session_id)
        evaluation.overall_score = detail.overallScore
        evaluation.overall_feedback = detail.overallFeedback
        evaluation.question_evaluations_json = json.dumps(
            [answer.model_dump(mode="json") for answer in detail.answers],
            ensure_ascii=False,
        )
        evaluation.strengths_json = json.dumps(detail.strengths, ensure_ascii=False)
        evaluation.improvements_json = json.dumps(detail.improvements, ensure_ascii=False)
        evaluation.reference_answers_json = json.dumps(
            [
                {
                    "questionIndex": answer.questionIndex,
                    "question": answer.question,
                    "referenceAnswer": answer.referenceAnswer,
                    "keyPoints": answer.keyPoints or [],
                }
                for answer in detail.answers
            ],
            ensure_ascii=False,
        )
        evaluation.interviewer_role = entity.role_type
        evaluation.interview_date = entity.start_time
        self.evaluation_repository.save(evaluation)

        entity.evaluate_status = "COMPLETED"
        entity.evaluate_error = None
        entity.updated_at = datetime.now(UTC)
        self.session_repository.save(entity)

        return VoiceEvaluationStatusResponse(
            evaluateStatus="COMPLETED",
            evaluateError=None,
            evaluation=detail,
        )

    def _build_evaluation_detail(
        self,
        entity: VoiceInterviewSessionEntity,
    ) -> VoiceEvaluationDetail:
        messages = self.message_repository.list_by_session_id(entity.id)
        answers: list[VoiceAnswerDetail] = []
        for message in messages:
            question = self._trim_to_none(message.ai_generated_text)
            answer = self._trim_to_none(message.user_recognized_text)
            if question is None and answer is None:
                continue
            if question is None:
                question = "语音回答记录"
            score = self._score_answer(answer)
            category = self._infer_category(question)
            answers.append(
                VoiceAnswerDetail(
                    questionIndex=len(answers),
                    question=question,
                    category=category,
                    userAnswer=answer,
                    score=score,
                    feedback=self._feedback_for_score(score),
                    referenceAnswer=(
                        f"参考思路：围绕{category}说明背景、个人动作、关键技术取舍和结果复盘。"
                    ),
                    keyPoints=["表达清楚", "结合实践", "说明取舍", "补充结果"],
                )
            )

        overall_score = (
            round(sum(answer.score for answer in answers) / len(answers))
            if answers
            else 0
        )
        return VoiceEvaluationDetail(
            sessionId=entity.id,
            totalQuestions=len(answers),
            overallScore=overall_score,
            overallFeedback=self._overall_feedback(overall_score, bool(answers)),
            strengths=["语音问答已形成有效记录"] if overall_score >= 60 else [],
            improvements=(
                ["建议补充问题背景、个人动作、技术取舍和量化结果"]
                if answers
                else ["请先完成至少一轮有效问答后再生成评估"]
            ),
            answers=answers,
        )

    def _get_entity(self, session_id: int) -> VoiceInterviewSessionEntity:
        entity = self.session_repository.find_by_id(session_id)
        if entity is None:
            raise BusinessError(
                ErrorCode.VOICE_SESSION_NOT_FOUND,
                f"会话不存在: {session_id}",
            )
        return entity

    def _determine_first_phase(self, request: CreateVoiceSessionRequest) -> str:
        if request.introEnabled:
            return "INTRO"
        if request.techEnabled is not False:
            return "TECH"
        if request.projectEnabled is not False:
            return "PROJECT"
        if request.hrEnabled is not False:
            return "HR"
        return "COMPLETED"

    def _normalize_status(self, status: str) -> str:
        normalized = status.upper()
        if normalized not in self.VALID_STATUSES:
            raise BusinessError(ErrorCode.BAD_REQUEST, f"无效的会话状态: {status}")
        return normalized

    def _to_session_response(self, entity: VoiceInterviewSessionEntity) -> VoiceSessionResponse:
        return VoiceSessionResponse(
            sessionId=entity.id,
            roleType=entity.role_type,
            currentPhase=entity.current_phase,
            status=entity.status,
            startTime=entity.start_time,
            plannedDuration=entity.planned_duration,
            webSocketUrl=f"ws://localhost:8080/ws/voice-interview/{entity.id}",
        )

    def _to_session_meta(self, entity: VoiceInterviewSessionEntity) -> VoiceSessionMeta:
        return VoiceSessionMeta(
            sessionId=entity.id,
            roleType=entity.role_type,
            status=entity.status,
            currentPhase=entity.current_phase,
            createdAt=entity.created_at,
            updatedAt=entity.updated_at,
            actualDuration=entity.actual_duration,
            messageCount=self.message_repository.count_by_session_id(entity.id),
            evaluateStatus=entity.evaluate_status,
            evaluateError=entity.evaluate_error,
        )

    @staticmethod
    def _to_message_dto(message: VoiceInterviewMessageEntity) -> VoiceInterviewMessageDTO:
        return VoiceInterviewMessageDTO(
            id=message.id,
            sessionId=message.session_id,
            messageType=message.message_type,
            phase=message.phase,
            userRecognizedText=message.user_recognized_text,
            aiGeneratedText=message.ai_generated_text,
            timestamp=message.timestamp,
            sequenceNum=message.sequence_num,
        )

    @staticmethod
    def _to_evaluation_detail(
        entity: VoiceInterviewEvaluationEntity | None,
    ) -> VoiceEvaluationDetail | None:
        if entity is None:
            return None
        answers = [
            VoiceAnswerDetail(**item)
            for item in VoiceInterviewService._load_json_list(
                entity.question_evaluations_json
            )
        ]
        return VoiceEvaluationDetail(
            sessionId=entity.session_id,
            totalQuestions=len(answers),
            overallScore=entity.overall_score or 0,
            overallFeedback=entity.overall_feedback or "",
            strengths=[
                str(item)
                for item in VoiceInterviewService._load_json_list(entity.strengths_json)
            ],
            improvements=[
                str(item)
                for item in VoiceInterviewService._load_json_list(
                    entity.improvements_json
                )
            ],
            answers=answers,
        )

    @staticmethod
    def _trim_to_none(text: str | None) -> str | None:
        if text is None:
            return None
        stripped = text.strip()
        return stripped or None

    @staticmethod
    def _load_json_list(raw: str | None) -> list:
        if not raw:
            return []
        try:
            value = json.loads(raw)
        except json.JSONDecodeError:
            return []
        return value if isinstance(value, list) else []

    @staticmethod
    def _score_answer(answer: str | None) -> int:
        if not answer:
            return 0
        if answer in {"不知道", "不会", "不清楚"}:
            return 20
        return min(90, 60 + len(answer) // 5)

    @staticmethod
    def _feedback_for_score(score: int) -> str:
        if score >= 80:
            return "回答较充分，建议继续补充量化结果。"
        if score >= 60:
            return "回答覆盖了基本要点，建议增加项目细节和技术取舍。"
        if score > 0:
            return "回答偏简略，建议按背景、动作、结果展开。"
        return "未形成有效回答。"

    @staticmethod
    def _overall_feedback(score: int, has_answers: bool) -> str:
        if not has_answers:
            return "本次语音面试未形成有效对话记录，暂无可评估内容。"
        if score >= 80:
            return "整体表现较好，语音回答具备一定完整度。"
        if score >= 60:
            return "整体达到基础要求，但项目细节、权衡分析和量化结果仍需加强。"
        return "当前语音回答信息不足，建议重新梳理核心经历后再练习。"

    @staticmethod
    def _infer_category(question: str) -> str:
        if "项目" in question or "经历" in question:
            return "项目深挖"
        if "自我介绍" in question or "介绍一下自己" in question:
            return "自我介绍"
        if "职业规划" in question or "为什么" in question or "优缺点" in question:
            return "HR问题"
        return "技术问题"

    @staticmethod
    def _duration_seconds(start: datetime, end: datetime) -> int:
        if start.tzinfo is None and end.tzinfo is not None:
            end = end.replace(tzinfo=None)
        if start.tzinfo is not None and end.tzinfo is None:
            start = start.replace(tzinfo=None)
        return max(0, round((end - start).total_seconds()))
