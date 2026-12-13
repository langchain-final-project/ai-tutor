"""Speech input authenticates first and leaves the existing tutor transaction in charge."""
from io import BytesIO
import json
from urllib.error import HTTPError, URLError

from fastapi.testclient import TestClient
import pytest

from app.tutor import speech_input as speech
from test_tutor_api import tutor, problem, start, turn, login


def test_transcription_has_bounded_multipart_and_hides_secret(monkeypatch):
    seen=[]
    def request(value, timeout):
        seen.append((value,timeout))
        return BytesIO(json.dumps({'text':' 여기서 왜 양변에 2를 곱하지? '}).encode())
    monkeypatch.setattr(speech,'urlopen',request)
    engine=speech.SpeechTranscriber('secret-test-key')
    result=engine.transcribe(b'audio-content','audio/webm;codecs=opus')
    assert result['text']=='여기서 왜 양변에 2를 곱하지?'
    request,timeout=seen[0]
    assert request.full_url=='https://api.openai.com/v1/audio/transcriptions' and timeout==30
    assert request.get_header('Authorization')=='Bearer secret-test-key'
    assert b'audio-content' in request.data and b'gpt-transcribe' in request.data
    assert b'name="language"\r\n\r\nko' in request.data
    assert 'secret-test-key' not in repr(engine)


@pytest.mark.parametrize('value',[b'bad json',b'[]',b'{}',b'{"text":null}',b'x'*100001],ids=['not-json','array','missing','null','oversized'])
def test_bad_response_does_not_create_a_question(value,monkeypatch):
    monkeypatch.setattr(speech,'urlopen',lambda *_args,**_kwargs:BytesIO(value))
    with pytest.raises(speech.SpeechInputError):speech.SpeechTranscriber('key').transcribe(b'audio','audio/mp4')


@pytest.mark.parametrize('value',['','   ','x'*2001],ids=['empty','whitespace','long'])
def test_empty_or_long_transcript_is_rejected(value,monkeypatch):
    monkeypatch.setattr(speech,'urlopen',lambda *_args,**_kwargs:BytesIO(json.dumps({'text':value}).encode()))
    with pytest.raises(ValueError):speech.SpeechTranscriber('key').transcribe(b'audio','audio/mp4')


@pytest.mark.parametrize('error',[HTTPError('https://example.com',401,'private provider text',{},None),URLError('private address')])
def test_provider_failure_is_safe_and_not_retried(error,monkeypatch):
    calls=[]
    def fail(*_args,**_kwargs):calls.append(1);raise error
    monkeypatch.setattr(speech,'urlopen',fail)
    with pytest.raises(speech.SpeechInputError) as caught:speech.SpeechTranscriber('key').transcribe(b'audio','audio/mp4')
    assert len(calls)==1 and 'private' not in str(caught.value)


def fake_transcriber(monkeypatch, result='여기서 왜 양변에 2를 곱하지?'):
    calls=[]
    class Fake:
        def transcribe(self,content,mime):
            calls.append((content,mime))
            return {'text':result,'model':'test-transcribe'}
    monkeypatch.setattr(speech.SpeechTranscriber,'from_env',classmethod(lambda cls:Fake()))
    return calls


def test_speech_is_separate_from_tutor_and_question_uses_current_session_and_work(tutor,monkeypatch):
    _,_,client,runner,_=tutor
    session=start(client,problem(client));session_id=session['id']
    calls=fake_transcriber(monkeypatch)
    response=client.post(f'/tutor-sessions/{session_id}/voice-question',files={'file':('q.webm',b'audio','audio/webm;codecs=opus')})
    assert response.status_code==200,response.text
    assert response.headers['cache-control']=='private, no-store'
    assert calls==[(b'audio','audio/webm')] and runner.calls==[]
    snapshot=client.get(f'/tutor-sessions/{session_id}').json()
    assert snapshot['events']==session['events'] and snapshot['revision']==session['revision']
    body=turn(intent='more_help',revision=snapshot['revision'])
    body.update(student_text=response.json()['text'],steps=[{'id':'s1','text':'2x+4=3x-3','state':'active'}])
    sent=client.post(f'/tutor-sessions/{session_id}/turns',json=body)
    assert sent.status_code==200,sent.text
    assert runner.calls[-1]['student_text']==response.json()['text']
    assert runner.calls[-1]['steps']==body['steps']


def test_speech_authentication_and_ownership_precede_provider_call(tutor,monkeypatch):
    _,app,client,_,_=tutor;session=start(client,problem(client))
    calls=fake_transcriber(monkeypatch);url=f"/tutor-sessions/{session['id']}/voice-question"
    with TestClient(app) as anonymous:
        assert anonymous.post(url,files={'file':('q.webm',b'audio','audio/webm')}).status_code==401
    login(client,'voice-other@example.com')
    assert client.post(url,files={'file':('q.webm',b'audio','audio/webm')}).status_code==404
    assert calls==[]


@pytest.mark.parametrize('content,mime',[(b'audio','image/png'),(b'','audio/webm'),(b'x'*(speech.MAX_AUDIO_BYTES+1),'audio/mp4')],ids=['image','empty','oversized'])
def test_invalid_uploads_do_not_call_provider(tutor,monkeypatch,content,mime):
    _,_,client,_,_=tutor;session=start(client,problem(client));calls=fake_transcriber(monkeypatch)
    response=client.post(f"/tutor-sessions/{session['id']}/voice-question",files={'file':('q',content,mime)})
    assert response.status_code==422 and calls==[]


def test_disabled_speech_does_not_read_or_require_a_real_key(monkeypatch):
    monkeypatch.setattr(speech,'dotenv_values',lambda _path:{})
    monkeypatch.setenv('DIDGO_SPEECH_ENABLED','0')
    with pytest.raises(speech.SpeechInputError,match='비활성화'):speech.SpeechTranscriber.from_env()
    monkeypatch.setenv('DIDGO_SPEECH_ENABLED','1');monkeypatch.setenv('OPENAI_API_KEY','')
    with pytest.raises(speech.SpeechInputError,match='OPENAI_API_KEY'):speech.SpeechTranscriber.from_env()


def test_no_reliable_speech_language_is_not_sent_as_a_question(monkeypatch):
    monkeypatch.setattr(speech,'urlopen',lambda *_args,**_kwargs:BytesIO(b'{"text":"hallucination", "languages":[]}'))
    with pytest.raises(ValueError,match='알아듣지'):speech.SpeechTranscriber('key').transcribe(b'audio','audio/webm')


def test_spoken_follow_up_reaches_existing_tutor_with_problem_and_work():
    from app.tutor.session_service import run_turn
    calls=[]
    class Model:
        def generate(self,problem,context,action):
            calls.append((problem,context,action))
            return {'message':'분모를 없애려면 양쪽의 모든 항에 같은 수를 곱해야 해요. 오른쪽 상수항에도 적용했나요?',
                    'model':'test-only', 'usage':{}}
    question='여기서 왜 양변에 2를 곱하지?'
    problem={'id':1,'subject':'mathematics','input_kind':'text','target_confirmed':True,
             'input_version_number':1,'source_text':'x/2+1=3','target_text':'x/2+1=3'}
    request={'intent':'more_help','student_text':question,
             'steps':[{'id':'s1','text':'x+2=6','state':'active'}]}
    result=run_turn(problem,{},[],request,model_client=Model())
    assert calls and calls[0][0]['target_text']==problem['target_text']
    assert calls[0][1]['student_text']==question
    assert calls[0][1]['steps']==request['steps']
    assert result['response']['reason']=='student_follow_up'
    assert result['response']['guidance']['kind']=='hint'
    assert result['response']['message']
