"""Create a disposable account only in mobile/compose.preview.yaml's local API.

The password is entered privately, never put in source code, logs, or command arguments.
"""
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
