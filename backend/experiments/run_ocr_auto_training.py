"""자동 학습 제어기가 유휴 GPU를 확보한 뒤 호출하는 로컬 전용 작업자."""
from qwen_beta.auto_worker import main

if __name__=='__main__':
    main()
