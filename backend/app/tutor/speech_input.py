"""Bounded, in-memory speech transcription. No tutor turn or audio is stored here."""

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from dotenv import dotenv_values


MAX_AUDIO_BYTES = 2 * 1024 * 1024
MODEL = 'gpt-transcribe'
AUDIO_TYPES = {'audio/webm': 'webm', 'video/webm': 'webm', 'audio/ogg': 'ogg',
               'audio/mp4': 'mp4', 'video/mp4': 'mp4', 'audio/wav': 'wav',
               'audio/x-wav': 'wav', 'audio/mpeg': 'mp3', 'audio/mp3': 'mp3',
               'audio/x-m4a': 'm4a', 'audio/m4a': 'm4a'}


class SpeechInputError(RuntimeError):
    pass


def validate_audio(content, content_type):
    mime = (content_type or '').split(';', 1)[0].strip().lower()
    if mime not in AUDIO_TYPES:
        raise ValueError('녹음 형식을 지원하지 않습니다. 다른 브라우저로 시도해 주세요.')
    if not content:
        raise ValueError('녹음된 소리가 없습니다. 마이크를 켜고 다시 말해 주세요.')
    if len(content) > MAX_AUDIO_BYTES:
        raise ValueError('녹음이 너무 큽니다. 질문을 짧게 나누어 말해 주세요.')
    return mime


@dataclass(frozen=True)
class SpeechTranscriber:
    api_key: str = field(default='', repr=False)
    model: str = MODEL

    @classmethod
    def from_env(cls):
        local = dotenv_values(Path(__file__).resolve().parents[3] / '.env')
        def setting(name, default=''):
            return str(os.getenv(name, local.get(name) or default)).strip()
        if setting('DIDGO_SPEECH_ENABLED', '1') != '1':
            raise SpeechInputError('음성 질문이 비활성화되어 있습니다.')
        key = setting('OPENAI_API_KEY')
        if not key:
            raise SpeechInputError('서버의 OPENAI_API_KEY를 설정한 뒤 음성 질문을 사용해 주세요.')
        return cls(key, setting('DIDGO_SPEECH_MODEL', MODEL))

    def transcribe(self, content, content_type):
        mime = validate_audio(content, content_type)
        boundary = 'didgo-audio-' + uuid4().hex
        fields = {'model': self.model, 'language': 'ko', 'response_format': 'json',
                  'prompt': '한국어 수학 수업에서 학생이 질문하는 음성입니다. 양변, 이항, 계수, 분모, 분배법칙. 들리는 말만 전사하고 답변이나 설명을 추가하지 마세요.'}
        parts = []
        for name, value in fields.items():
            parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode())
        parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="file"; '
                      f'filename="question.{AUDIO_TYPES[mime]}"\r\nContent-Type: {mime}\r\n\r\n').encode())
        parts.extend([content, f'\r\n--{boundary}--\r\n'.encode()])
        request = Request('https://api.openai.com/v1/audio/transcriptions', data=b''.join(parts),
                          headers={'Authorization': 'Bearer ' + self.api_key,
                                   'Content-Type': 'multipart/form-data; boundary=' + boundary})
        try:
            with urlopen(request, timeout=30) as response:
                raw = response.read(100_001)
        except HTTPError as error:
            # Provider prose can contain input. Only expose the numeric status.
            raise SpeechInputError(f'음성 인식 서버가 응답하지 못했어요. (HTTP {error.code})') from None
        except (URLError, OSError):
            raise SpeechInputError('음성 인식 서버에 연결하지 못했어요. 다시 시도하거나 질문을 직접 입력해 주세요.') from None
        try:
            if len(raw) > 100_000:
                raise ValueError()
            value = json.loads(raw)
            text = value.get('text') if isinstance(value, dict) else None
            if not isinstance(text, str):
                raise ValueError()
        except (ValueError, TypeError):
            raise SpeechInputError('음성 인식 응답을 확인하지 못했어요. 다시 말해 주세요.') from None
        text = text.strip()
        if not text or value.get('languages') == []:
            raise ValueError('질문을 알아듣지 못했어요. 마이크에 가까이 다시 말해 주세요.')
        if len(text) > 2000:
            raise ValueError('질문이 너무 깁니다. 짧게 나누어 말해 주세요.')
        return {'text': text, 'model': self.model}
