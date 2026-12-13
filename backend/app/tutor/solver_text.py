"""SOL wording for tool-backed text tutor actions, preserving existing tool evidence."""

from time import monotonic

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from app.ocr.terra import TerraVisionError
from .solver_config import solver_model, solver_transport, strict_output_schema
from .session_model import TutorModelError, _student_message
from .teaching_policy import TEACHING_VERSION, build_text_messages
from .inference import model_slot, record_usage
from .solver_config import SOL_MODEL


class TutorMessage(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)
    message: str = Field(min_length=1, max_length=16000)


class SolverTextTutorClient:
    def __init__(self, transport=None, *, model=None):
        self.model = model or solver_model()
        if model and transport is None:
            raise ValueError('명시적인 모델 선택에는 해당 모델의 전송 설정이 필요합니다.')
        self.transport = transport or solver_transport()

    def generate(self, problem, context, action):
        system, user = build_text_messages(problem, context, action)
        text = user['content']
        if len(text.encode('utf-8')) > 48000:
            raise TutorModelError('한 번에 다룰 내용이 너무 길어요. 풀이 대상을 좁혀 주세요.')
        payload = {'model': self.model, 'store': False, 'service_tier': 'default',
                   'instructions': system['content'],
                   'input': [{'role': 'user', 'content': [{'type': 'input_text', 'text': text}]}],
                   'reasoning': {'effort': 'medium' if action == 'answer' else 'low'},
                   'max_output_tokens': 4096,
                   'text': {'verbosity': 'low', 'format': {'type': 'json_schema', 'name': 'tutor_message',
                                                          'strict': True, 'schema': strict_output_schema(TutorMessage)}}}
        started = monotonic()
        try:
            with model_slot('sol' if self.model == SOL_MODEL else 'terra'):
                response = self.transport.generate_response(payload)
            if isinstance(usage := response.get('usage'), dict):
                record_usage(usage)
            if response.get('status') != 'completed' or response.get('model') != self.model:
                raise TutorModelError('풀이 모델의 완료된 응답을 받지 못했어요.')
            result = TutorMessage.model_validate_json(response['text'])
            message = _student_message(result.message)
            if not message:
                raise TutorModelError('학생에게 보여줄 튜터 답변을 받지 못했어요.')
        except (TerraVisionError, ValidationError, KeyError, TypeError, ValueError):
            raise TutorModelError('풀이 모델의 응답 형식을 확인하지 못했어요.') from None
        return {'message': message, 'model': self.model,
                'usage': {**(response.get('usage') or {}), 'provider': 'openai', 'request_profile': 'responses',
                          'prompt_version': f'solver-tool-tutor-{TEACHING_VERSION}', 'model_request_seconds': round(monotonic()-started,4)}}
