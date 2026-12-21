# mobile/compose.preview.yaml의 로컬 API에만 임시 테스트 계정 생성
# 소스 코드와 명령 이력, 로그에 비밀번호가 남지 않도록 화면에 표시하지 않고 입력
import getpass
import json
import urllib.error
import urllib.request

email = input('테스트 계정 이메일: ').strip()
name = input('이름: ').strip() or '딛고 테스트'
password = getpass.getpass('테스트 비밀번호 (8자 이상): ')
if len(password) < 8:
    raise SystemExit('8자 이상 입력해 주세요.')
payload = json.dumps({'email': email, 'name': name, 'password': password, 'password_confirmation': password}).encode()
request = urllib.request.Request('http://127.0.0.1:8011/auth/signup', data=payload, headers={'Content-Type': 'application/json'})
try:
    with urllib.request.urlopen(request, timeout=15) as response:
        if response.status == 201:
            print('로컬 테스트 계정을 만들었어요. 앱에서 로그인해 주세요.')
except urllib.error.HTTPError as error:
    print('이미 가입된 이메일이에요.' if error.code == 409 else f'계정을 만들지 못했어요. HTTP {error.code}')
