"""面试日程基础闭环服务"""

import re
from datetime import UTC, datetime

from app.core.errors import BusinessError, ErrorCode
from app.models.interview_schedule import InterviewScheduleEntity
from app.repositories.interview_schedule_repository import InterviewScheduleRepository
from app.schemas.interview_schedule import (
    CreateInterviewScheduleRequest,
    InterviewScheduleDTO,
    InterviewStatus,
    ParseInterviewScheduleRequest,
    ParseInterviewScheduleResponse,
)


class InterviewScheduleService:
    VALID_STATUSES = {"PENDING", "COMPLETED", "CANCELLED", "RESCHEDULED"}
    CHINESE_NUMBERS = {
        "一": 1,
        "二": 2,
        "三": 3,
        "四": 4,
        "五": 5,
        "六": 6,
        "七": 7,
        "八": 8,
        "九": 9,
        "十": 10,
    }

    TIME_PATTERN_FEISHU = re.compile(
        r"(?:时间|时段)[：:]\s*(\d{4}[-/]\d{2}[-/]\d{2}\s+\d{2}:\d{2})"
    )
    LINK_PATTERN_FEISHU = re.compile(r"https://meeting\.feishu\.cn/[^\s\n]+")
    COMPANY_PATTERN_FEISHU = re.compile(r"(?:公司|单位|组织)[：:]\s*([^\s\n]{1,50})")
    POSITION_PATTERN_FEISHU = re.compile(r"(?:岗位|职位|职务)[：:]\s*([^\s\n]{1,50})")
    ROUND_PATTERN_FEISHU = re.compile(r"第\s*[一二三四五六七八九十\d]+\s*[轮场]")

    TIME_PATTERN_TENCENT = re.compile(r"(\d{4}[-/]\d{2}[-/]\d{2})\s+(\d{2}:\d{2})")
    MEETING_ID_PATTERN_TENCENT = re.compile(r"(?:会议号|ID)[：:]?\s*(\d{9,})")
    PASSWORD_PATTERN_TENCENT = re.compile(r"密码[：:]?\s*(\d{4,})")
    COMPANY_PATTERN_TENCENT = re.compile(r"(?:公司|单位)[：:]\s*([^\s\n]{1,50})")
    POSITION_PATTERN_TENCENT = re.compile(r"(?:岗位|职位)[：:]\s*([^\s\n]{1,50})")

    LINK_PATTERN_ZOOM = re.compile(r"https://zoom\.us/j/[^\s\n]+")
    DATE_PATTERN_ZOOM = re.compile(r"(\d{4}[-/]\d{2}[-/]\d{2})")
    HOUR_PATTERN_ZOOM = re.compile(r"(\d{1,2}:\d{2})")
    ROUND_NUMBER_PATTERN = re.compile(r"[一二三四五六七八九十]|\d+")

    def __init__(self, repository: InterviewScheduleRepository) -> None:
        self.repository = repository

    def parse(
        self,
        request: ParseInterviewScheduleRequest,
    ) -> ParseInterviewScheduleResponse:
        raw_text = request.rawText
        if raw_text is None or not raw_text.strip():
            return ParseInterviewScheduleResponse(
                success=False,
                data=None,
                confidence=0.0,
                parseMethod="none",
                log="输入文本为空",
            )

        result = self._try_rule_parsing(raw_text, request.source)
        if self._is_valid_parse_result(result):
            return ParseInterviewScheduleResponse(
                success=True,
                data=result,
                confidence=0.95,
                parseMethod="rule",
                log="规则解析成功",
            )

        return ParseInterviewScheduleResponse(
            success=False,
            data=None,
            confidence=0.0,
            parseMethod="none",
            log="解析失败",
        )

    def create(self, request: CreateInterviewScheduleRequest) -> InterviewScheduleDTO:
        entity = InterviewScheduleEntity(
            company_name=request.companyName,
            position=request.position,
            interview_time=request.interviewTime,
            interview_type=request.interviewType or "VIDEO",
            meeting_link=request.meetingLink,
            round_number=request.roundNumber or 1,
            interviewer=request.interviewer,
            notes=request.notes,
            status="PENDING",
        )
        return self._to_dto(self.repository.save(entity))

    def update(
        self,
        schedule_id: int,
        request: CreateInterviewScheduleRequest,
    ) -> InterviewScheduleDTO:
        entity = self._get_entity(schedule_id)
        entity.company_name = request.companyName
        entity.position = request.position
        entity.interview_time = request.interviewTime
        entity.interview_type = request.interviewType or "VIDEO"
        entity.meeting_link = request.meetingLink
        entity.round_number = request.roundNumber or 1
        entity.interviewer = request.interviewer
        entity.notes = request.notes
        entity.updated_at = datetime.now(UTC)
        return self._to_dto(self.repository.save(entity))

    def delete(self, schedule_id: int) -> None:
        if not self.repository.delete(schedule_id):
            raise BusinessError(
                ErrorCode.INTERVIEW_SCHEDULE_NOT_FOUND,
                f"面试日程不存在: {schedule_id}",
            )

    def update_status(
        self,
        schedule_id: int,
        status: InterviewStatus,
    ) -> InterviewScheduleDTO:
        self._validate_status(status)
        entity = self._get_entity(schedule_id)
        entity.status = status
        entity.updated_at = datetime.now(UTC)
        return self._to_dto(self.repository.save(entity))

    def get_all(
        self,
        status: str | None,
        start: datetime | None,
        end: datetime | None,
    ) -> list[InterviewScheduleDTO]:
        if start is not None and end is not None:
            entities = self.repository.list_by_time_between(start, end)
        elif status is not None:
            normalized_status = self._normalize_status(status)
            entities = self.repository.list_by_status(normalized_status)
        else:
            entities = self.repository.list_all()
        return [self._to_dto(entity) for entity in entities]

    def get_by_id(self, schedule_id: int) -> InterviewScheduleDTO:
        return self._to_dto(self._get_entity(schedule_id))

    def update_expired_interviews(self, cutoff: datetime) -> int:
        return self.repository.update_expired_pending(cutoff)

    def _get_entity(self, schedule_id: int) -> InterviewScheduleEntity:
        entity = self.repository.find_by_id(schedule_id)
        if entity is None:
            raise BusinessError(
                ErrorCode.INTERVIEW_SCHEDULE_NOT_FOUND,
                f"面试日程不存在: {schedule_id}",
            )
        return entity

    def _try_rule_parsing(
        self,
        raw_text: str,
        source: str | None,
    ) -> CreateInterviewScheduleRequest | None:
        normalized_source = source.lower() if source else None
        if normalized_source == "feishu":
            return self._parse_feishu(raw_text)
        if normalized_source == "tencent":
            return self._parse_tencent(raw_text)
        if normalized_source == "zoom":
            return self._parse_zoom(raw_text)

        if any(marker in raw_text for marker in ("飞书", "Feishu", "meeting.feishu.cn")):
            result = self._parse_feishu(raw_text)
            if self._is_valid_parse_result(result):
                return result

        if any(marker in raw_text for marker in ("腾讯会议", "Tencent Meeting", "会议号")):
            result = self._parse_tencent(raw_text)
            if self._is_valid_parse_result(result):
                return result

        if "Zoom" in raw_text or "zoom.us" in raw_text:
            result = self._parse_zoom(raw_text)
            if self._is_valid_parse_result(result):
                return result

        for parser in (self._parse_feishu, self._parse_tencent, self._parse_zoom):
            result = parser(raw_text)
            if self._is_valid_parse_result(result):
                return result
        return None

    def _parse_feishu(self, raw_text: str) -> CreateInterviewScheduleRequest | None:
        data: dict = {"interviewType": "VIDEO"}
        time_match = self.TIME_PATTERN_FEISHU.search(raw_text)
        if time_match:
            data["interviewTime"] = self._parse_datetime(time_match.group(1))

        link_match = self.LINK_PATTERN_FEISHU.search(raw_text)
        if link_match:
            data["meetingLink"] = link_match.group(0)

        company_match = self.COMPANY_PATTERN_FEISHU.search(raw_text)
        if company_match:
            data["companyName"] = company_match.group(1).strip()

        position_match = self.POSITION_PATTERN_FEISHU.search(raw_text)
        if position_match:
            data["position"] = position_match.group(1).strip()

        round_match = self.ROUND_PATTERN_FEISHU.search(raw_text)
        if round_match:
            data["roundNumber"] = self._parse_round_number(round_match.group(0))

        return self._build_parse_request(data)

    def _parse_tencent(self, raw_text: str) -> CreateInterviewScheduleRequest | None:
        data: dict = {"interviewType": "VIDEO"}
        time_match = self.TIME_PATTERN_TENCENT.search(raw_text)
        if time_match:
            data["interviewTime"] = self._parse_datetime(
                f"{time_match.group(1)} {time_match.group(2)}"
            )

        meeting_parts: list[str] = []
        meeting_id_match = self.MEETING_ID_PATTERN_TENCENT.search(raw_text)
        password_match = self.PASSWORD_PATTERN_TENCENT.search(raw_text)
        if meeting_id_match:
            meeting_parts.append(f"会议号: {meeting_id_match.group(1)}")
        if password_match:
            meeting_parts.append(f"密码: {password_match.group(1)}")
        if meeting_parts:
            data["meetingLink"] = " ".join(meeting_parts)

        company_match = self.COMPANY_PATTERN_TENCENT.search(raw_text)
        if company_match:
            data["companyName"] = company_match.group(1).strip()

        position_match = self.POSITION_PATTERN_TENCENT.search(raw_text)
        if position_match:
            data["position"] = position_match.group(1).strip()

        return self._build_parse_request(data)

    def _parse_zoom(self, raw_text: str) -> CreateInterviewScheduleRequest | None:
        data: dict = {"interviewType": "VIDEO"}
        link_match = self.LINK_PATTERN_ZOOM.search(raw_text)
        if link_match:
            data["meetingLink"] = link_match.group(0)

        date_match = self.DATE_PATTERN_ZOOM.search(raw_text)
        hour_match = self.HOUR_PATTERN_ZOOM.search(raw_text)
        if date_match and hour_match:
            data["interviewTime"] = self._parse_datetime(
                f"{date_match.group(1)} {hour_match.group(1)}"
            )

        return self._build_parse_request(data)

    def _build_parse_request(self, data: dict) -> CreateInterviewScheduleRequest | None:
        if not all(data.get(key) for key in ("companyName", "position", "interviewTime")):
            return None
        return CreateInterviewScheduleRequest(
            companyName=data["companyName"],
            position=data["position"],
            interviewTime=data["interviewTime"],
            interviewType=data.get("interviewType") or "VIDEO",
            meetingLink=data.get("meetingLink"),
            roundNumber=data.get("roundNumber") or 1,
            interviewer=data.get("interviewer"),
            notes=data.get("notes"),
        )

    @staticmethod
    def _parse_datetime(value: str) -> datetime | None:
        normalized = value.strip().replace("/", "-").replace("T", " ")
        for pattern in ("%Y-%m-%d %H:%M", "%Y-%m-%d %H:%M:%S"):
            try:
                return datetime.strptime(normalized, pattern)
            except ValueError:
                continue
        try:
            return datetime.fromisoformat(value.strip())
        except ValueError:
            return None

    def _parse_round_number(self, text: str) -> int:
        match = self.ROUND_NUMBER_PATTERN.search(text.strip())
        if not match:
            return 1
        value = match.group(0)
        if value.isdigit():
            return int(value)
        return self.CHINESE_NUMBERS.get(value, 1)

    @staticmethod
    def _is_valid_parse_result(result: CreateInterviewScheduleRequest | None) -> bool:
        return (
            result is not None
            and bool(result.companyName)
            and bool(result.position)
            and result.interviewTime is not None
        )

    def _normalize_status(self, status: str) -> str:
        normalized = status.upper()
        self._validate_status(normalized)
        return normalized

    def _validate_status(self, status: str) -> None:
        if status not in self.VALID_STATUSES:
            raise BusinessError(ErrorCode.BAD_REQUEST, f"无效的面试状态: {status}")

    @staticmethod
    def _to_dto(entity: InterviewScheduleEntity) -> InterviewScheduleDTO:
        return InterviewScheduleDTO(
            id=entity.id,
            companyName=entity.company_name,
            position=entity.position,
            interviewTime=entity.interview_time,
            interviewType=entity.interview_type,
            meetingLink=entity.meeting_link,
            roundNumber=entity.round_number,
            interviewer=entity.interviewer,
            notes=entity.notes,
            status=entity.status,
            createdAt=entity.created_at,
            updatedAt=entity.updated_at,
        )
